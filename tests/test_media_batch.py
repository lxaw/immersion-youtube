"""Test FFmpeg timing and end-of-file checks with generated local recordings."""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media_batch as media


def recording(path, seconds=62.25, extra=(), voice=None):
    args = [media.imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error',
            '-nostdin', '-f', 'lavfi', '-i', 'color=c=black:s=768x432:r=8']
    if voice:
        args += ['-i', str(voice)]
    else:
        args += ['-f', 'lavfi', '-i', 'anullsrc=r=16000:cl=mono']
    args += [*extra, '-t', str(seconds), '-c:v', 'libx264', '-c:a', 'aac',
             '-movflags', '+faststart', '-threads', '2', str(path)]
    subprocess.run(args, check=True, timeout=30)


class MediaBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.video = cls.root / '字幕 movie.mp4'
        recording(cls.video)

    def setUp(self):
        self.events = []
        self.stop = threading.Event()

    def capture(self, *args):
        self.events.append(args)

    def test_auto_covers_entire_recording_and_resumes_in_order(self):
        def picture(jpeg):
            self.assertTrue(jpeg.startswith(b'\xff\xd8') and jpeg.endswith(b'\xff\xd9'))
            return '畫面' if images.call_count <= 2 else ''

        with patch.object(media.local_ocr, 'available', return_value=True), \
             patch.object(media.local_asr, 'available', return_value=True), \
             patch.object(media.local_ocr, 'read_frame', side_effect=picture) as images, \
             patch.object(media.local_asr, 'transcribe', return_value='聲音') as speech:
            duration = media.scan_file(self.video, 'auto', 0, self.stop, self.capture)
            self.assertEqual(duration, 62.25)
            self.assertEqual(self.events[0], (0.5, duration, '畫面', 0, 0.5, 'picture'))
            self.assertEqual(self.events[2][3:6], (1.0, 6.0, 'speech'))
            self.assertEqual(self.events[-1][0], duration)
            self.assertEqual(images.call_count, 125)
            self.assertTrue(all(len(args.args[0]) <= 160000 for args in speech.call_args_list))
            for last, current in zip(self.events, self.events[1:]):
                self.assertEqual(last[4], current[3])

            self.events.clear()
            media.scan_file(self.video, 'picture', 60.25, self.stop, self.capture)
            self.assertEqual(self.events[0][3], 60.25)
            self.assertEqual(self.events[-1][0], duration)
            self.assertFalse(any(event[2] for event in self.events))

    def test_stop_and_truncated_input_never_report_full_duration(self):
        def cancel(*args):
            self.capture(*args)
            self.stop.set()

        with patch.object(media.local_asr, 'available', return_value=True), \
             patch.object(media.local_asr, 'transcribe', return_value=''):
            media.scan_file(self.video, 'speech', 0, self.stop, cancel)
            self.assertEqual(len(self.events), 1)
            self.assertLess(self.events[-1][0], 62)
            self.stop.clear()
            truncated = self.root / 'incomplete.mp4'
            data = self.video.read_bytes()
            truncated.write_bytes(data[:len(data) * 2 // 3])
            with self.assertRaises(ValueError):
                media.scan_file(truncated, 'speech', 0, self.stop, self.capture)
            self.assertTrue(all(t < duration for t, duration, *_ in self.events))

    def test_unreadable_files_and_playlists(self):
        playlist = self.root / 'playlist.m3u8'
        playlist.write_text('#EXTM3U\n#EXTINF:42,\nhttps://example.invalid/section.ts\n#EXT-X-ENDLIST\n')
        for bad in (self.root, self.root / 'missing', playlist):
            with self.assertRaises(ValueError):
                media.scan_file(bad, 'auto', 0, self.stop, self.capture)
        with self.assertRaises(ValueError):
            media.scan_file(self.video, 'auto', 70, self.stop, self.capture)

    @unittest.skipUnless(os.environ.get('IMMERSION_TEST_VISION') == '1' and media.local_ocr.available()
                         and media.local_asr.available(), 'Requires macOS with Vision and local SenseVoice')
    def test_picture_and_real_mandarin_audio_in_one_file(self):
        source = self.root / 'mixed.mp4'
        text = "drawtext=fontfile=/System/Library/Fonts/STHeiti Medium.ttc:text=我們一起去散步:fontsize=32:" \
               "fontcolor=white:x=(w-tw)/2:y=h-58:enable='gte(t,5)'"
        recording(source, 7, ['-vf', text], media.local_asr.DATA / 'zh.wav')
        total = media.scan_file(source, 'auto', 0, self.stop, self.capture)
        self.assertEqual(total, 7)
        self.assertTrue(any('早上' in text and mode == 'speech' for _, _, text, _, _, mode in self.events),
                        self.events)
        self.assertTrue(any('散步' in text and mode == 'picture' for _, _, text, _, _, mode in self.events),
                        self.events)
        self.assertEqual(self.events[-1][0], 7)
