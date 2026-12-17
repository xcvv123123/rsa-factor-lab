#!/usr/bin/env python3
"""Optional independent verification with installed PARI/GP or yafu executables."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time

from factorlab.runner import decimal_integer


def _run_tool(command, source, directory, timeout):
    options = {"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session":True}
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, cwd=directory, shell=False, **options)
    try:
        stdout, stderr = process.communicate(source, timeout=timeout)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            # Terminate this known process and children spawned by factor tools.
            try:
                subprocess.run([os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32", "taskkill.exe"),
                                "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.kill()
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        raise


def cross_validate(n, gp=None, yafu=None, timeout=30):
    n = decimal_integer(n)
    outcomes = []
    for name, executable in (("PARI/GP", gp), ("yafu", yafu)):
        if not executable:
            continue
        begin = time.perf_counter()
        record = {"tool": name, "n":str(n), "timestamp_utc":datetime.now(timezone.utc).isoformat()}
        try:
            if Path(executable).is_file():
                executable = Path(executable).resolve()
            # Each tool runs in its own directory: optional tool log/config files
            # cannot overwrite user project files. Never invoke a shell.
            with tempfile.TemporaryDirectory(prefix="factorlab-verify-") as directory:
                if name == "PARI/GP":
                    command = [str(executable), "-q", "-f"]
                    source = f'M=factor({n}); for(i=1,matsize(M)[1],for(j=1,M[i,2],print("FACTOR:",M[i,1]))); quit;\n'
                    completed = _run_tool(command, source, directory, timeout)
                    matches = re.findall(r"FACTOR:\s*(\d+)", completed.stdout)
                else:
                    command = [str(executable), f"factor({n})", "-threads", "1"]
                    completed = _run_tool(command, None, directory, timeout)
                    matches = re.findall(r"(?:P|PRP|prp)\d+\s*=\s*(\d+)", completed.stdout)
                factors = [int(x) for x in matches]
                product = 1
                for factor in factors:
                    product *= factor
                record.update(returncode=completed.returncode, factors=[str(x) for x in factors],
                              verified=bool(factors and product == n and all(x > 1 for x in factors)),
                              stdout=completed.stdout[-24000:], stderr=completed.stderr[-4000:])
                if not record["verified"]:
                    record["note"] = "未解析出乘积等于 n 的完整因子列表。请检查工具原始输出，不能据此断言算法错误。"
        except subprocess.TimeoutExpired:
            record.update(verified=False, status="timeout", note="达到时限后已尝试终止外部进程树；清理最多额外等待 7 秒")
        except OSError as exc:
            record.update(verified=False, status="unavailable", note=str(exc))
        record["elapsed_ms"] = (time.perf_counter()-begin)*1000
        outcomes.append(record)
    return {"n":str(n), "results":outcomes,
            "note":"外部工具耗时含进程启动、初始化和文件 I/O，不能直接等同于代理算术时间。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("n")
    parser.add_argument("--gp", help="已安装 gp 可执行文件的完整路径")
    parser.add_argument("--yafu", help="已安装 yafu 可执行文件的完整路径")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.gp and not args.yafu:
        parser.error("至少提供 --gp 或 --yafu；本项目不捆绑外部工具")
    if not 1 <= args.timeout <= 600:
        parser.error("timeout 范围 1–600 秒")
    try:
        result = cross_validate(args.n, args.gp, args.yafu, args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(output+"\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
