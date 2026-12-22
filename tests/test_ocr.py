import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ocr


class FrameReaderTests(unittest.TestCase):
    def test_invalid_or_oversized_payload_does_not_start_worker(self):
        with patch.object(local_ocr.subprocess, "Popen") as start:
            for data in [None, "hello", b"", b"not an image", b"\xff\xd8" + bytes(2_000_000)]:
                with self.assertRaises(ValueError):
                    local_ocr.read_frame(data)
            start.assert_not_called()

    def test_non_mac_systems_can_use_other_caption_sources(self):
        with patch.object(local_ocr.sys, "platform", "linux"):
            self.assertFalse(local_ocr.available())
            with self.assertRaisesRegex(RuntimeError, "macOS"):
                local_ocr.read_frame(b"\xff\xd8")

    @unittest.skipUnless(os.environ.get("IMMERSION_TEST_VISION") == "1" and local_ocr.available(),
                         "Set IMMERSION_TEST_VISION=1 on macOS with Chrome and Playwright")
    def test_chinese_captions_and_controls(self):
        # Make original, in-memory subtitle frames using the browser instead
        # of checking a screenshot from a copyrighted video into the project.
        import base64
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page()

            def frame(lines):
                encoded = page.evaluate("""lines => {
                    const image = document.createElement('canvas');
                    image.width = 960; image.height = 150;
                    const ctx = image.getContext('2d');
                    ctx.fillStyle = '#202020'; ctx.fillRect(0, 0, 960, 150);
                    ctx.fillStyle = '#eeeeee'; ctx.font = '16px sans-serif';
                    ctx.fillText('0:20 / 16:43', 20, 120);
                    ctx.fillText('更多影片', 831, 135);
                    ctx.textAlign = 'center'; ctx.font = '30px sans-serif';
                    lines.forEach((line, i) => ctx.fillText(line, 480, 77 + 39*i));
                    return image.toDataURL('image/jpeg', 0.88).split(',')[1];
                }""", lines)
                return base64.b64decode(encoded)

            try:
                with self.assertRaises(ValueError):
                    local_ocr.read_frame(b"\xff\xd8malformed")
                self.assertEqual(local_ocr.read_frame(frame([])), "")
                text = local_ocr.read_frame(frame(["今天的天氣很好，", "我們一起去散步。"]))
                self.assertIn("今天", text)
                self.assertIn("散步", text)
                self.assertNotIn("影片", text)
                self.assertIn("学习", local_ocr.read_frame(frame(["学习中文很有意思。"])))
            finally:
                browser.close()
                local_ocr._stop()
