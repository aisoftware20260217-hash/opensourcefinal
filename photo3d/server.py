"""Loopback-only web app. Run: python -m photo3d.server"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import urlparse, parse_qs
import uuid

from .pipeline import ROOT, run_depth

JOBS = {}
STATE_LOCK = threading.Lock()
BUSY = False
CANCEL = {}
INPAINT_ATTEMPTS = ((320, 70, 140, 300), (224, 40, 80, 180))

class SimpleBackgroundRequested(Exception):
    pass
MAX_UPLOAD = 20 * 1024 * 1024
INPAINT_PYTHON = Path.home() / ".venvs/photo3d-inpaint/bin/python"


def worker(job_id, data, size):
    global BUSY
    try:
        manifest = run_depth(data, ROOT / "outputs" / job_id, size)
        result = {"state": "done", "manifest": manifest, "base": f"/outputs/{job_id}/"}
    except Exception as error:
        result = {"state": "error", "error": str(error)}
    with STATE_LOCK:
        JOBS[job_id] = result
        BUSY = False


def inpaint_worker(job_id, source, mode='standard'):
    global BUSY
    folder = ROOT / "outputs" / source
    destination = folder / "inpainting" / job_id
    report_path = destination / "report.json"
    try:
        destination.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        attempts = []
        if mode == 'simple':
            raise SimpleBackgroundRequested()
        for size, width, context, limit in (INPAINT_ATTEMPTS[-1:] if mode == 'fast' else INPAINT_ATTEMPTS):
            args = [str(INPAINT_PYTHON), '-u', str(ROOT / "scripts/inpainting_cpu.py"),
                "--image", str(folder / "image.png"), "--depth", str(folder / "depth.npy"),
                "--outdir", str(destination), "--report", str(report_path), "--size", str(size), "--background-width", str(width),
                "--context-width", str(context), "--context-width-2", str(width), "--repair-plate", "--export-comparison"]
            phase = 'standard' if size == 320 else 'retry_fast'
            with (destination / f"run-{size}.log").open("w") as log:
                process = subprocess.Popen(args, cwd=ROOT, stdout=log, stderr=log)
                attempt_start = time.monotonic()
                try:
                    while process.poll() is None:
                        elapsed = time.monotonic() - started
                        with STATE_LOCK:
                            cancelled = CANCEL.get(job_id, False)
                            JOBS[job_id] = {"state": "running", "phase": phase, "elapsed_seconds": round(elapsed), "size": size}
                        if cancelled:
                            raise InterruptedError('보완 작업을 중단했습니다. 기본 사진은 계속 사용할 수 있습니다.')
                        if time.monotonic() - attempt_start >= limit:
                            raise subprocess.TimeoutExpired(args, limit)
                        time.sleep(.5)
                except BaseException as error:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill(); process.wait()
                    if isinstance(error, subprocess.TimeoutExpired):
                        attempts.append({"size": size, "timed_out": True})
                        if size == 320:
                            continue
                        raise RuntimeError('표준 보완과 빠른 재시도 모두 시간 제한을 넘었습니다. 기본 보기는 유지됩니다. 사진을 작게 줄이거나 더 단순한 사진으로 시도해 주세요.') from error
                    raise
            attempts.append({"size": size, "returncode": process.returncode})
            if not process.returncode:
                break
            # Retry only time/resource failures, never conceal malformed inputs.
            raise RuntimeError('보완 처리에 실패했습니다. 결과 폴더의 run 로그를 확인해 주세요.')
        (destination / 'attempts.json').write_text(json.dumps(attempts, indent=2))
        report = json.loads(report_path.read_text()) if report_path.exists() else {}
        if process.returncode or not (destination / "protected.ply").is_file():
            raise RuntimeError(report.get("error", "보완 처리에 실패했습니다. 결과 폴더의 run.log를 확인해 주세요."))
        result = {"state": "done", "mesh": f"/outputs/{source}/inpainting/{job_id}/protected.ply",
                  "raw_mesh": f"/outputs/{source}/inpainting/{job_id}/result.ply",
                  "baseline": f"/outputs/{source}/inpainting/{job_id}/single-layer.ply",
                  "plate": f"/outputs/{source}/inpainting/{job_id}/repair-plate.png",
                  "seconds": round(time.monotonic() - started, 2), "image_size": report.get("image_size"), "retried": len(attempts) > 1}
    except Exception as error:
        result = {"state": "error", "error": str(error)}
        if destination.exists():
            (destination / 'attempts.json').write_text(json.dumps(locals().get('attempts', []), indent=2))
        if isinstance(error, SimpleBackgroundRequested) or (isinstance(error, RuntimeError) and '표준 보완과 빠른 재시도 모두 시간 제한' in str(error)):
            try:
                import sys
                with STATE_LOCK:
                    if CANCEL.get(job_id):
                        raise InterruptedError('보완 작업을 중단했습니다. 기본 사진은 계속 사용할 수 있습니다.')
                fallback = destination / 'simple'
                with STATE_LOCK:
                    JOBS[job_id] = {"state":"running", "phase":"simple_background", "elapsed_seconds":round(time.monotonic()-started), "size":224}
                command = [sys.executable, str(ROOT / 'scripts/simple_background.py'), str(folder / 'image.png'), str(folder / 'depth.npy'), str(fallback)]
                completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
                with STATE_LOCK:
                    if CANCEL.get(job_id):
                        raise InterruptedError('보완 작업을 중단했습니다. 기본 사진은 계속 사용할 수 있습니다.')
                if completed.returncode:
                    raise RuntimeError(completed.stderr[-1000:])
                report = json.loads((fallback / 'fallback.json').read_text())
                base = f'/outputs/{source}/inpainting/{job_id}/simple/'
                result = {"state":"done", "mesh":base+'protected.ply', "baseline":base+'single-layer.ply', "plate":base+'repair-plate.png', "requested_simple":mode == 'simple',
                          "fallback":"simple_background", "retried":mode != 'simple', "seconds":round(time.monotonic()-started,2), "image_size":report['image_size']}
            except InterruptedError as cancelled:
                result = {"state":"error", "error":str(cancelled)}
            except Exception as fallback_error:
                result = {"state":"error", "error":f'간단 배경 보완도 완료하지 못했습니다. 기본 보기는 유지됩니다. {fallback_error}'}
    with STATE_LOCK:
        JOBS[job_id] = result
        CANCEL.pop(job_id, None)
        BUSY = False


class Handler(BaseHTTPRequestHandler):
    def json_response(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def local_request(self):
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in allowed:
            self.json_response({"error": "로컬 주소로 접속해 주세요."}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://{host}" for host in allowed}:
            self.json_response({"error": "다른 사이트에서의 요청은 허용하지 않습니다."}, 403)
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        path = urlparse(self.path).path
        if path == "/api/health":
            return self.json_response({"ready": True, "device": "cpu", "busy": BUSY,
                                       "inpainting_ready": INPAINT_PYTHON.is_file() and (ROOT / "vendor/3d-photo-inpainting/checkpoints/color-model.pth").is_file()})
        if path.startswith("/api/jobs/"):
            with STATE_LOCK:
                result = JOBS.get(path.rsplit("/", 1)[1])
            return self.json_response(result or {"error": "작업을 찾을 수 없습니다."}, 200 if result else 404)
        if path == "/api/demo":
            target = ROOT / "outputs/demo/manifest.json"
            if target.is_file():
                return self.json_response({"state": "done", "manifest": json.loads(target.read_text()), "base": "/outputs/demo/"})
            return self.json_response({"error": "예제 결과가 없습니다. 사진을 선택해 주세요."}, 404)
        if path == "/api/examples":
            catalog = ROOT / "dist/demo/demo.json"
            examples = json.loads(catalog.read_text()) if catalog.is_file() else []
            for example in examples:
                example['base'] = '/demo/' + example['base'].removeprefix('./')
                if example.get('quality_report'):
                    example['quality_report'] = '/demo/' + example['quality_report'].removeprefix('./')
                for key in ('mesh', 'raw_mesh', 'plate', 'baseline'):
                    if example.get('precomputed') and example['precomputed'].get(key):
                        example['precomputed'][key] = '/demo/' + example['precomputed'][key].removeprefix('./')
            return self.json_response(examples)
        if path.startswith('/demo/'):
            base, relative = ROOT / 'dist/demo', path[len('/demo/'):] or 'index.html'
        elif path.startswith("/outputs/"):
            base, relative = ROOT / "outputs", path[len("/outputs/"):]
        else:
            base, relative = ROOT / "web", "index.html" if path == "/" else path.lstrip("/")
        target = (base / relative).resolve()
        if target.is_dir():
            target = (target / 'index.html').resolve()
        if not target.is_relative_to(base.resolve()) or not target.is_file():
            return self.json_response({"error": "파일을 찾을 수 없습니다."}, 404)
        if target.suffix not in {".html", ".js", ".css", ".png", ".jpg", ".json", ".npy", ".ply", ".txt", ".webm", ".mp4"}:
            return self.json_response({"error": "지원하지 않는 파일입니다."}, 403)
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        global BUSY
        if not self.local_request():
            return
        url = urlparse(self.path)
        if url.path.startswith('/api/cancel/'):
            job_id = url.path.rsplit('/', 1)[-1]
            with STATE_LOCK:
                if job_id not in CANCEL:
                    return self.json_response({"error": "중단할 보완 작업이 없습니다."}, 404)
                CANCEL[job_id] = True
            return self.json_response({"cancelling": True})
        if url.path == "/api/comparison-video":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if not 0 < length <= 64 * 1024 * 1024 or self.headers.get("Content-Type", "").split(";", 1)[0] != "video/webm":
                return self.json_response({"error": "64MB 이하의 WebM 영상만 저장할 수 있습니다."}, 400)
            data = self.rfile.read(length)
            if len(data) != length or not data.startswith(bytes.fromhex("1a45dfa3")):
                return self.json_response({"error": "올바른 WebM 영상이 아닙니다."}, 400)
            variant = parse_qs(url.query).get("version", [""])[0]
            filename = {"enhanced": "photo3d-enhanced.webm", "models": "photo3d-models.webm", "expansion": "photo3d-expansion.webm", "four-way": "photo3d-four-way.webm", "width": "photo3d-width.webm", "travel": "photo3d-travel.webm", "repair": "photo3d-repair.webm", "other-photos": "photo3d-other-photos.webm"}.get(variant, "photo3d-comparison.webm")
            if variant == "stretch":
                filename = "photo3d-stretch-study.webm"
            if variant == "cross-photo-cut":
                filename = "photo3d-cross-photo-cut.webm"
            if variant == 'quality':
                filename = 'photo3d-quality-suite.webm'
            if variant == 'inpainting-evidence':
                filename = 'photo3d-inpainting-evidence.webm'
            if variant in ('stretch-evidence', 'expansion-evidence', 'protection-evidence'):
                filename = f'photo3d-{variant}.webm'
            target = ROOT / "outputs/videos" / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return self.json_response({"saved": True, "file": f"/outputs/videos/{filename}"})
        if url.path == "/api/inpaint":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length < 1024:
                    raise ValueError()
                payload = json.loads(self.rfile.read(length))
                source = payload["source"]
                mode = payload.get('mode', 'standard')
                if mode not in ('standard', 'fast', 'simple'):
                    raise ValueError()
                if not isinstance(source, str) or not re.fullmatch(r"demo|[a-f0-9]{32}", source):
                    raise ValueError()
                folder = ROOT / "outputs" / source
                if not (folder / "depth.npy").is_file() or not (folder / "image.png").is_file():
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                return self.json_response({"error": "먼저 사진의 깊이 지도를 생성해 주세요."}, 400)
            if mode != 'simple' and not INPAINT_PYTHON.is_file():
                return self.json_response({"error": "Inpainting 전용 환경이 없습니다. README의 준비 절차를 확인해 주세요."}, 503)
            with STATE_LOCK:
                if BUSY:
                    return self.json_response({"error": "다른 작업을 처리 중입니다. 완료 후 다시 시도해 주세요."}, 409)
                BUSY = True
                job_id = uuid.uuid4().hex
                JOBS[job_id] = {"state": "running"}
                CANCEL[job_id] = False
            threading.Thread(target=inpaint_worker, args=(job_id, source, mode), daemon=True).start()
            return self.json_response({"job": job_id}, 202)
        if url.path != "/api/depth":
            return self.json_response({"error": "알 수 없는 요청입니다."}, 404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            size = int(parse_qs(url.query).get("size", [392])[0])
        except ValueError:
            return self.json_response({"error": "잘못된 요청 형식입니다."}, 400)
        if not 0 < length <= MAX_UPLOAD or size not in (280, 392, 518):
            return self.json_response({"error": "사진은 20MB 이하, 해상도는 280/392/518로 선택해 주세요."}, 400)
        with STATE_LOCK:
            if BUSY:
                return self.json_response({"error": "다른 사진을 처리 중입니다. 완료 후 다시 시도해 주세요."}, 409)
            BUSY = True
        data = self.rfile.read(length)
        job_id = uuid.uuid4().hex
        with STATE_LOCK:
            JOBS[job_id] = {"state": "running"}
            # Only retain recent job metadata; exported files stay on disk.
            if len(JOBS) > 100:
                del JOBS[next(iter(JOBS))]
        threading.Thread(target=worker, args=(job_id, data, size), daemon=True).start()
        self.json_response({"job": job_id}, 202)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Photo3D: http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
