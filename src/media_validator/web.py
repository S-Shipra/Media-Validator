"""Small local web dashboard for running and reviewing validations."""
from __future__ import annotations

import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .core import VIDEO_EXTENSIONS, load_profile, validate_path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "profiles" / "spec.json"
JOBS: dict[str, dict] = {}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def send_json(self, data: object, status: int = 200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/profiles":
            try:
                spec = json.loads(SPEC.read_text(encoding="utf-8"))
                self.send_json({"profiles": spec["profiles"], "validation": spec.get("validation", {})})
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
        elif path.startswith("/api/jobs/"):
            job = JOBS.get(path.rsplit("/", 1)[-1])
            # The CSV is stored as bytes for download and cannot be encoded as JSON.
            # Keep job polling metadata-only; the CSV has its own download route.
            public_job = {key: value for key, value in job.items() if key != "csv"} if job else {"error": "Job not found"}
            self.send_json(public_job, 200 if job else 404)
        elif path.startswith("/api/reports/"):
            job = JOBS.get(path.rsplit("/", 1)[-1])
            if not job or not job.get("csv"):
                self.send_error(404, "Report not found")
                return
            content = job["csv"]
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{job["id"]}.csv"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        else:
            if path == "/":
                self.path = "/index.html"
            super().do_GET()

    def do_POST(self):
        if urlparse(self.path).path != "/api/validate":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 2_000_000:
                self.send_json({"error": "Request too large"}, 413)
                return
            data = json.loads(self.rfile.read(length))
            folder = Path(data.get("folder", "")).expanduser().resolve()
            if not folder.is_dir():
                self.send_json({"error": "Choose an existing folder on this computer."}, 400)
                return
            spec = json.loads(SPEC.read_text(encoding="utf-8"))
            profile_name = data.get("profile", "broadcast_hd")
            profile = load_profile(SPEC, profile_name)
            workers = int(data.get("workers", 1))
            timeout = int(data.get("timeout", 30))
            if not 1 <= workers <= 16 or timeout < 1:
                self.send_json({"error": "Workers must be 1–16 and timeout must be positive."}, 400)
                return
            paths = sorted(p for p in (folder.rglob("*") if data.get("recursive") else folder.glob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS)
            if len(paths) > 5000:
                self.send_json({"error": "This run exceeds the 5,000 file safety limit."}, 400)
                return
            job_id = uuid.uuid4().hex[:10]
            JOBS[job_id] = {"id": job_id, "status": "running", "profile": profile_name, "folder": str(folder), "total": len(paths), "done": 0, "workers": workers, "rows": [], "csv": "", "logs": []}

            def run():
                job = JOBS[job_id]
                def check(path):
                    return validate_path(path, profile, spec.get("validation", {}), timeout, data.get("ffprobe", "ffprobe"))

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {pool.submit(check, path): path for path in paths}
                    for future in as_completed(futures):
                        path = futures[future]
                        try:
                            row = future.result()
                        except Exception as exc:
                            row = {"file": str(path), "status": "UNREADABLE", "errors": str(exc), "warnings": "", "issues": str(exc)}
                        job["rows"].append(row)
                        job["done"] += 1
                        issue = row.get("issues") or "OK"
                        job["logs"].append(f'{row["status"]:18} {path.name}: {issue}')
                import csv
                import io
                columns = ["file", "status", "container", "duration_seconds", "width", "height", "fps", "bitrate", "video_codec", "frame_rate_mode", "audio_codec", "audio_channels", "audio_sample_rate", "errors", "warnings", "issues"]
                output = io.StringIO(newline="")
                writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(job["rows"])
                job["csv"] = output.getvalue().encode("utf-8-sig")
                job["status"] = "complete"

            threading.Thread(target=run, daemon=True).start()
            self.send_json({"id": job_id})
        except (ValueError, OSError, KeyError, json.JSONDecodeError) as exc:
            self.send_json({"error": str(exc)}, 400)

    def log_message(self, format, *args):
        logging.info("%s - %s", self.address_string(), format % args)


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Launch the MediaCheck local dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"MediaCheck dashboard: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping MediaCheck dashboard")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
