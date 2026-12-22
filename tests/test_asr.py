import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_asr


class LocalSpeechTests(unittest.TestCase):
    def test_malformed_and_excess_audio(self):
        for invalid in (b"x", b"\0" * (960000 + 2), "wrong type"):
            with self.assertRaises(ValueError):
                local_asr.transcribe(invalid)

    def test_missing_model_is_optional(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(local_asr, "DATA", Path(tmp)):
            self.assertFalse(local_asr.available())
            with self.assertRaises(RuntimeError):
                local_asr.transcribe(b"\0" * 32000)

    def test_recognition_and_silence(self):
        sample = local_asr.DATA / "zh.wav"
        if not local_asr.available() or not sample.is_file():
            self.skipTest("Optional SenseVoice release and test audio are not installed")
        with wave.open(str(sample)) as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (16000, 1, 2))
            pcm = wav.readframes(wav.getnframes())
        text = local_asr.transcribe(pcm)
        self.assertIn("早上", text)
        self.assertIn("下午", text)
        self.assertEqual(local_asr.transcribe(bytes(len(pcm))), "")


if __name__ == "__main__":
    unittest.main()
