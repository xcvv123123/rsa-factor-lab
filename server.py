#!/usr/bin/env python3
"""Offline HTTP service; Python 3.10+, no required third-party packages."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import threading
import traceback
from urllib.parse import parse_qs, urlparse
import uuid
import webbrowser

from factorlab import __version__
from factorlab.algorithms import ALGORITHMS
from factorlab.arithmetic import ArithmeticProxy
from factorlab.primes import generate_semiprime
from factorlab.runner import validate_request, run_factor, run_batch, bounded_number

ROOT = Path(__file__).resolve().parent


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


class JobStore:
    def __init__(self, data_dir):
        self.directory = Path(data_dir)/"jobs"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.jobs, self.cancels = {}, {}
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="factorlab")
        for path in sorted(self.directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:100]:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("status") in ("running", "queued"):
                    data.update(status="failed", error="上次服务退出中断了实验，请按原配置重新运行")
                self.jobs[data["id"]] = data
            except (OSError, ValueError, KeyError):
                continue

    def _save(self, job):
        target = self.directory/(job["id"]+".json")
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(json_bytes(job))
        temporary.replace(target)

    def submit(self, config):
        with self.lock:
            if sum(j["status"] in ("queued", "running") for j in self.jobs.values()) >= 6:
                raise ValueError("最多同时排队 6 个任务，请等待或取消已有任务")
            job_id = uuid.uuid4().hex
            total = len(config["bits"])*len(config["profiles"])*len(config["algorithms"])*config["repeats"] if config["kind"] == "batch" else 1
            job = {"id": job_id, "kind": config["kind"], "status": "queued",
                   "created_at": datetime.now(timezone.utc).isoformat(),
                   "config": config, "progress": {"done": 0, "total": total}}
            self.jobs[job_id] = job
            self.cancels[job_id] = threading.Event()
            self._save(job)
        self.pool.submit(self._work, job_id)
        return {"id": job_id, "status": "queued"}

    def _work(self, job_id):
        with self.lock:
            job = self.jobs[job_id]
            job["status"] = "running"
            config = job["config"]
            event = self.cancels[job_id]
            if event.is_set():
                job["status"] = "cancelled"
                self._save(job)
                return
        try:
            if config["kind"] == "batch":
                def progress(done, total):
                    with self.lock:
                        job["progress"] = {"done": done, "total": total}
                result = run_batch(config, progress, event.is_set)
            else:
                result = run_factor(**{k:v for k,v in config.items() if k != "kind"}, cancel=event.is_set)
            with self.lock:
                job["result"] = result
                job["status"] = "cancelled" if event.is_set() else "completed"
                if job["status"] == "completed":
                    job["progress"]["done"] = job["progress"]["total"]
                self._save(job)
        except Exception as exc:
            traceback.print_exc()
            with self.lock:
                job.update(status="failed", error=f"{type(exc).__name__}: {exc}")
                self._save(job)

    def get(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError("实验不存在")
            # Response serialization is synchronous; return a snapshot of changing
            # metadata and immutable finished result without copying huge traces.
            job = dict(self.jobs[job_id])
            job["progress"] = dict(job["progress"])
            return job

    def cancel(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError("实验不存在")
            event = self.cancels.get(job_id)
            if event:
                event.set()
                if self.jobs[job_id]["status"] == "queued":
                    self.jobs[job_id]["status"] = "cancelled"
                    self._save(self.jobs[job_id])
            return {"id": job_id, "status": self.jobs[job_id]["status"], "cancel_requested": bool(event)}

    def history(self):
        with self.lock:
            jobs = []
            for job in sorted(self.jobs.values(), key=lambda j:j["created_at"], reverse=True)[:100]:
                row = {k:v for k,v in job.items() if k not in ("result", "config")}
                row.update(n=job["config"].get("n"), algorithm=job["config"].get("algorithm"))
                if job.get("result"):
                    row["result_status"] = job["result"].get("status")
                jobs.append(row)
            return {"jobs": jobs}


def export_csv(result):
    output = io.StringIO(newline="")
    columns = ["n", "bits", "profile", "repeat", "algorithm", "status", "elapsed_ms",
               "arithmetic_ms", "operations", "seed", "factors", "verified", "time_limit", "max_ops"]
    writer = csv.DictWriter(output, columns)
    writer.writeheader()
    for row in result.get("rows", [result]):
        item = {key: row.get(key, "") for key in columns}
        item["operations"] = row.get("metrics", {}).get("operations", 0)
        item["factors"] = " * ".join(row.get("factors", []))
        writer.writerow(item)
    return ("\ufeff"+output.getvalue()).encode("utf-8")


def export_report(job):
    result = job["result"]
    safe = lambda x: html.escape(str(x))
    if job["kind"] == "batch":
        cols = ["algorithm", "bits", "profile", "runs", "successes", "success_rate", "median_ms", "t90_ms"]
        body = "<h2>批量实验汇总</h2><table><tr>"+"".join(f"<th>{safe(c)}</th>" for c in cols)+"</tr>"
        for row in result["summary"]:
            body += "<tr>"+"".join(f"<td>{safe(row.get(c,''))}</td>" for c in cols)+"</tr>"
        body += "</table><h2>复杂度拟合</h2><pre>"+safe(json.dumps(result["fits"], ensure_ascii=False, indent=2))+"</pre>"
    else:
        body = f"<h2>{safe(result['status'])}</h2><p>n = {safe(result['n'])}</p><p>因子：{safe(' × '.join(result['factors']) or '未得到非平凡因子')}</p>"
        compact = {k:v for k,v in result.items() if k not in ("trace", "events")}
        body += "<pre>"+safe(json.dumps(compact, ensure_ascii=False, indent=2))+"</pre>"
    document = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>RSA 分解实验报告</title>
<style>body{{max-width:1000px;margin:48px auto;padding:0 24px;font:16px/1.7 system-ui;color:#163335}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #c9dad8;padding:8px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f6f5;padding:20px}}@media print{{body{{margin:0}}}}</style>
<h1>RSA 大整数分解实验报告</h1><p>实验 ID：{safe(job['id'])}<br>UTC 时间：{safe(job['created_at'])}</p>{body}
<h2>计量与结论边界</h2><p>运算数为算术代理调用次数。内存为当前运算操作数与结果的原始位宽估算，非 RSS。模幂内部乘法不单独计数。采样或达到 trace 上限时完整计数仍保留。Miller–Rabin 大整数素性判断属于概率检验。超时样本属于删失观察。</p>
<p>64–160 位教学样本的拟合外推不能证明 1024/2048 位 RSA 的破解成本或安全等级。报告未执行外部 PARI/GP 或 yafu 验证；可使用附带脚本自行复核。</p></html>"""
    return document.encode("utf-8")


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FactorLab/"+__version__

        def log_message(self, fmt, *args):
            # Keep polling quiet; errors remain visible in the terminal.
            if len(args) > 1 and str(args[1]).startswith(("4", "5")):
                super().log_message(fmt, *args)

        def send(self, data, content_type="application/json; charset=utf-8", status=200, filename=None):
            if isinstance(data, (dict, list)):
                data = json_bytes(data)
            if isinstance(data, str):
                data = data.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def check_host(self):
            host = self.headers.get("Host", "").split(":")[0].lower()
            if host not in ("localhost", "127.0.0.1"):
                raise ValueError("只接受本机访问")
            origin = self.headers.get("Origin")
            if origin and origin not in ("http://"+self.headers["Host"],):
                raise ValueError("请求来源不匹配")

        def do_GET(self):
            try:
                self.check_host()
                parsed = urlparse(self.path)
                path, query = parsed.path, parse_qs(parsed.query)
                if path == "/api/info":
                    snapshot = ArithmeticProxy(15, "probe", trace_mode="off").snapshot()
                    return self.send({"version": __version__, "backend": snapshot.get("backend", "python-int"),
                                      "algorithms": [{"id":key, "name": val["name"], "description": val.get("description", "")} for key,val in ALGORITHMS.items()]})
                if path == "/api/history":
                    return self.send(store.history())
                if path.startswith("/api/jobs/"):
                    parts = path.strip("/").split("/")
                    if len(parts) not in (3, 4) or len(parts[2]) != 32 or any(c not in "0123456789abcdef" for c in parts[2]):
                        raise KeyError("实验不存在")
                    job = store.get(parts[2])
                    if len(parts) == 3:
                        return self.send(job)
                    if parts[3] != "export":
                        raise KeyError("接口不存在")
                    if "result" not in job:
                        raise ValueError("实验尚未结束，暂不能导出")
                    fmt = query.get("format", ["json"])[0]
                    prefix = "factorlab-"+job["id"][:8]
                    if fmt == "json":
                        return self.send(job, filename=prefix+".json")
                    if fmt == "csv":
                        return self.send(export_csv(job["result"]), "text/csv; charset=utf-8", filename=prefix+".csv")
                    if fmt == "report":
                        return self.send(export_report(job), "text/html; charset=utf-8", filename=prefix+"-report.html")
                    if fmt == "jsonl":
                        if job["kind"] == "batch":
                            raise ValueError("批量任务不保存逐步 trace，请选择单次实验")
                        result = job["result"]
                        records = [{"record_type":"metadata", **{k:v for k,v in result.items() if k not in ("trace", "events")}}]
                        records += [{"record_type":"operation", **r} for r in result.get("trace", [])]
                        records += [{"record_type":"event", **r} for r in result.get("events", [])]
                        data = b"\n".join(json_bytes(r) for r in records)+b"\n"
                        return self.send(data, "application/x-ndjson; charset=utf-8", filename=prefix+"-trace.jsonl")
                    raise ValueError("导出格式无效")
                files = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                         "/app.js": ("app.js", "text/javascript"), "/styles.css": ("styles.css", "text/css"),
                         "/static/app.js": ("app.js", "text/javascript"), "/static/styles.css": ("styles.css", "text/css")}
                if path == "/favicon.ico":
                    return self.send(b"", "image/x-icon", status=204)
                if path not in files:
                    raise KeyError("页面不存在")
                name, mime = files[path]
                return self.send((ROOT/"static"/name).read_bytes(), mime+"; charset=utf-8")
            except KeyError as exc:
                self.send({"error": str(exc).strip("'")}, status=404)
            except ValueError as exc:
                self.send({"error": str(exc)}, status=400)
            except Exception:
                traceback.print_exc()
                self.send({"error": "服务错误，请查看终端日志"}, status=500)

        def do_POST(self):
            try:
                self.check_host()
                if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                    raise ValueError("请使用 application/json")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("请求体须为 1–65536 字节")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("请求须为 JSON 对象")
                path = urlparse(self.path).path
                if path == "/api/generate":
                    bits = bounded_number(body.get("bits", 64), "位宽", 8, 160, True)
                    seed = bounded_number(body.get("seed", 42), "随机种子", 0, 2**32-1, True)
                    profile = body.get("profile", "balanced")
                    if profile not in ("balanced", "close", "small", "smooth"):
                        raise ValueError("样本类型无效")
                    return self.send(generate_semiprime(bits, profile=profile, seed=seed))
                if path == "/api/jobs":
                    return self.send(store.submit(validate_request(body)), status=202)
                if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                    return self.send(store.cancel(path.split("/")[3]))
                raise KeyError("接口不存在")
            except (ValueError, TypeError) as exc:
                self.send({"error": str(exc)}, status=400)
            except KeyError as exc:
                self.send({"error": str(exc).strip("'")}, status=404)
            except Exception:
                traceback.print_exc()
                self.send({"error": "服务错误，请查看终端日志"}, status=500)
    return Handler


def main():
    parser = argparse.ArgumentParser(description="RSA 分解实验与可视化平台（本地离线）")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=ROOT/"data")
    parser.add_argument("--open", action="store_true", help="启动后打开浏览器")
    args = parser.parse_args()
    store = JobStore(args.data_dir)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store))
    except OSError as exc:
        print(f"启动失败：{exc}\n可改用：python server.py --port 8766", flush=True)
        return 1
    print(f"FactorLab {__version__} | http://127.0.0.1:{args.port}\n按 Ctrl+C 退出。实验保存在 {args.data_dir}", flush=True)
    if args.open:
        webbrowser.open(f"http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("正在停止实验…", flush=True)
    finally:
        for event in store.cancels.values():
            event.set()
        server.server_close()
        store.pool.shutdown(wait=True, cancel_futures=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
