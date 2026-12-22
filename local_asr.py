"""Optional on-device Mandarin captions. Only --setup ever contacts the network."""
import argparse
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
import threading
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "asr"
RELEASE = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{RELEASE}.tar.bz2"
SHA256 = "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e"
SIZES = {"model.int8.onnx": 239233841, "tokens.txt": 315894}
SAMPLE_RATE = 16000
_lock = threading.Lock()
_recognizer = None


def _installed():
    try:
        return all((DATA / filename).stat().st_size == size for filename, size in SIZES.items())
    except OSError:
        return False


def available() -> bool:
    """Check for model files and working native libraries without loading model weights."""
    if not _installed():
        return False
    try:
        import numpy
        import sherpa_onnx
    except (ImportError, OSError):
        return False
    return hasattr(sherpa_onnx.OfflineRecognizer, "from_sense_voice")


def transcribe(pcm: bytes) -> str:
    """Decode up to 30 seconds of signed 16-bit little-endian, 16 kHz mono samples."""
    if not isinstance(pcm, bytes) or len(pcm) % 2 or len(pcm) > SAMPLE_RATE * 2 * 30:
        raise ValueError("Expected up to 30 seconds of 16 kHz mono PCM16 audio.")
    if len(pcm) < SAMPLE_RATE:  # Less than half a second provides too little context.
        return ""
    if not available():
        raise RuntimeError("Local speech recognition is unavailable. Run local_asr.py --setup.")

    import numpy as np
    import sherpa_onnx

    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    if np.max(np.abs(samples)) < 0.002:
        return ""
    global _recognizer
    with _lock:
        if _recognizer is None:
            _recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(DATA / "model.int8.onnx"),
                tokens=str(DATA / "tokens.txt"),
                language="zh", use_itn=True, num_threads=2,
            )
        stream = _recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
        _recognizer.decode_stream(stream)
        return stream.result.text.strip()


def _install_model(archive: Path):
    digest = hashlib.sha256()
    with archive.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise RuntimeError("The SenseVoice download failed verification. Please retry setup.")

    # Copy only the required regular files. Install them once extraction succeeds.
    files = {f"{RELEASE}/{name}": name for name in (*SIZES, "README.md", "test_wavs/zh.wav")}
    with tempfile.TemporaryDirectory(dir=DATA) as temp:
        with tarfile.open(archive, "r|bz2") as bundle:
            for member in bundle:
                if member.name in files and member.isfile():
                    target = Path(temp) / Path(files[member.name]).name
                    with bundle.extractfile(member) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)
        for filename, size in SIZES.items():
            if (Path(temp) / filename).stat().st_size != size:
                raise RuntimeError("The speech model was incomplete. Please retry setup.")
        for file in Path(temp).iterdir():
            file.replace(DATA / file.name)


def setup():
    if not _installed():
        DATA.mkdir(parents=True, exist_ok=True)
        print("Downloading SenseVoice for local Mandarin captions (163 MB)…", flush=True)
        with tempfile.TemporaryDirectory(dir=DATA) as temp:
            archive = Path(temp) / "sense-voice.tar.bz2"
            subprocess.run(["curl", "--fail", "--location", "--retry", "2", "--output", str(archive), URL],
                           check=True)
            _install_model(archive)
    if not available():
        raise SystemExit("Install the speech runtime with .venv/bin/python -m pip install -r requirements-asr.txt")
    print("Local Mandarin speech recognition is ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="Download and verify the SenseVoice model")
    if parser.parse_args().setup:
        setup()
    else:
        print("Local Mandarin speech recognition is " + ("ready." if available() else "unavailable."))
