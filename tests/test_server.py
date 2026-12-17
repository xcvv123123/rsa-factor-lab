import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import JobStore, make_handler
from factorlab.runner import validate_request


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.store = JobStore(Path(cls.temp.name))
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.store))
        cls.url = f"http://127.0.0.1:{cls.http.server_port}"
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        for event in cls.store.cancels.values():
            event.set()
        cls.http.shutdown()
        cls.http.server_close()
        cls.store.pool.shutdown(wait=True, cancel_futures=True)
        cls.temp.cleanup()

    def request(self, path, body=None):
        request = Request(self.url+path, data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type":"application/json"} if body is not None else {})
        with urlopen(request, timeout=10) as response:
            return response.read(), dict(response.headers)

    def test_round_trip_export_and_persistence(self):
        payload, _ = self.request("/api/jobs", {"n":"1022117", "algorithm":"qs", "time_limit":2,
                                               "max_ops":100000, "params":{"B1":100}})
        job_id = json.loads(payload)["id"]
        deadline = time.monotonic()+5
        while time.monotonic() < deadline:
            payload, _ = self.request("/api/jobs/"+job_id)
            job = json.loads(payload)
            if job["status"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(.01)
        self.assertEqual(job["status"], "completed", job)
        self.assertEqual(job["result"]["status"], "factored")
        for fmt, marker in (("csv", b"operations"), ("jsonl", b"record_type"), ("report", b"<!doctype html>"), ("json", b"result")):
            payload, headers = self.request(f"/api/jobs/{job_id}/export?format={fmt}")
            self.assertIn(marker, payload)
            self.assertIn("attachment", headers["Content-Disposition"])
        saved = json.loads((Path(self.temp.name)/"jobs"/(job_id+".json")).read_text(encoding="utf-8"))
        self.assertTrue(saved["result"]["verified"])
        history = json.loads(self.request("/api/history")[0])
        self.assertIn(job_id, [j["id"] for j in history["jobs"]])

    def test_info_and_generation(self):
        info = json.loads(self.request("/api/info")[0])
        self.assertEqual(len(info["algorithms"]), 7)
        sample = json.loads(self.request("/api/generate", {"bits":64,"profile":"close","seed":1})[0])
        self.assertEqual(int(sample["n"]).bit_length(), 64)

    def test_validation_and_static_paths(self):
        for path, body in (("/api/jobs", {"n":"1e9"}), ("/api/generate", {"bits":2048})):
            with self.assertRaises(HTTPError) as caught:
                self.request(path, body)
            self.assertEqual(caught.exception.code, 400)
        with self.assertRaises(HTTPError) as caught:
            self.request("/../server.py")
        self.assertEqual(caught.exception.code, 404)

    def test_queued_cancel_is_immediate_and_persisted(self):
        gate = threading.Event()
        self.store.pool.submit(gate.wait, 3)
        try:
            job_id = self.store.submit(validate_request({"n":"1022117"}))["id"]
            self.store.cancel(job_id)
            self.assertEqual(self.store.get(job_id)["status"], "cancelled")
            saved = json.loads((Path(self.temp.name)/"jobs"/(job_id+".json")).read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "cancelled")
        finally:
            gate.set()


if __name__ == "__main__":
    unittest.main()
