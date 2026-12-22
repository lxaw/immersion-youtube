"""Local macOS Vision worker for small JPEG crops of video subtitles."""

import atexit
import json
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import threading


_ROOT = Path(__file__).resolve().parent
_SOURCE = _ROOT / "ocr.swift"
_HELPER = _ROOT / "data" / "ocr" / "read-subtitles"
_lock = threading.Lock()
_worker = None


def _built():
    if getattr(sys, 'frozen', False):
        return _HELPER.is_file()
    return _HELPER.is_file() and _HELPER.stat().st_mtime_ns >= _SOURCE.stat().st_mtime_ns


def available():
    """Report whether this Mac has a helper or the tools to build it."""
    return sys.platform == "darwin" and (
        _built() or (_SOURCE.is_file() and shutil.which("swiftc") is not None)
    )


def _build():
    if _built():
        return
    _HELPER.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=_HELPER.parent) as work:
        output = Path(work) / "read-subtitles"
        build = subprocess.run(
            ["swiftc", "-O", "-module-cache-path", str(Path(work) / "modules"),
             str(_SOURCE), "-o", str(output)],
            capture_output=True, text=True, timeout=120,
        )
        if build.returncode:
            raise RuntimeError("Cannot compile the Apple Vision reader. " + build.stderr[:500])
        output.replace(_HELPER)


def _stop():
    global _worker
    if _worker is None:
        return
    worker, _worker = _worker, None
    if worker.poll() is None:
        worker.kill()
    worker.wait()
    worker.stdin.close()
    worker.stdout.close()


atexit.register(_stop)


def read_frame(jpeg: bytes) -> str:
    """Return a centered Chinese subtitle or '' when none was recognized."""
    global _worker
    if not isinstance(jpeg, bytes) or not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 2_000_000:
        raise ValueError("Send a JPEG crop of the subtitle area up to 2 MB.")
    if not available():
        raise RuntimeError("On-screen subtitle recognition needs macOS and the Swift compiler.")
    with _lock:
        try:
            if _worker is None or _worker.poll() is not None or not _built():
                _stop()
                _build()
                _worker = subprocess.Popen(
                    [str(_HELPER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            # A single warm worker keeps Vision's language models loaded and
            # bounds memory when several HTTP requests arrive together.
            _worker.stdin.write(len(jpeg).to_bytes(4, "big") + jpeg)
            _worker.stdin.flush()
            if not select.select([_worker.stdout], [], [], 20)[0]:
                _stop()
                raise RuntimeError("Apple Vision timed out reading the frame.")
            response = json.loads(_worker.stdout.readline(65536))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
            _stop()
            raise RuntimeError("The local Apple Vision reader could not run.") from error
        if "invalid" in response:
            raise ValueError(response["invalid"])
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["text"]
