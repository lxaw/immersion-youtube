import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transcript_text import parse_transcript_text


class CopiedTranscriptTests(unittest.TestCase):
    def test_youtube_copy_with_header_wrapping_and_language_footer(self):
        content = (
            "\ufeffTranscript\r\nSearch in video\r\n\r\n"
            "0:02\r\n今天我们一起去\r\n探索这座城市。\r\n"
            "0:06\t早上的街道特别安静。\r\nChinese (Simplified) (auto-generated)"
        )
        self.assertEqual(parse_transcript_text(content), [
            {"start": 2, "end": 6, "text": "今天我们一起去 探索这座城市。", "translation": ""},
            {"start": 6, "end": 11, "text": "早上的街道特别安静。", "translation": ""},
        ])

    def test_long_video_and_repeated_displayed_second(self):
        cues = parse_transcript_text(
            "[59:59]字幕一\n1:00:00 字幕二\n1:00:00\n字幕三\n1:00:25\n字幕四"
        )
        self.assertEqual([(c["start"], c["end"]) for c in cues],
                         [(3599, 3600), (3600, 3610), (3625, 3630)])
        self.assertEqual(cues[1]["text"], "字幕二 字幕三")

    def test_ui_text_and_speech_containing_clock_time(self):
        cues = parse_transcript_text(
            "显示转录稿\n\u200e0：00\n现在是 4:50 了。\n0：03\u00a0出发吧。\n中文（自动生成）"
        )
        self.assertEqual([c["text"] for c in cues], ["现在是 4:50 了。", "出发吧。"])

    def test_no_usable_timestamps(self):
        for content in ("", "No timestamps here.", "0:00\n0:02", "1:60 Invalid", "1:61:05 Invalid"):
            self.assertEqual(parse_transcript_text(content), [])
        with self.assertRaises(ValueError):
            parse_transcript_text(None)

    def test_language_names_as_speech_beside_a_language_footer(self):
        cues = parse_transcript_text("0:00\n中文\n0:02\nEnglish\nChinese (Simplified)")
        self.assertEqual([cue["text"] for cue in cues], ["中文", "English"])

    def test_long_untimed_block_does_not_break_tokenization(self):
        with self.assertRaisesRegex(ValueError, "timestamps"):
            parse_transcript_text("0:00\n" + "字" * 5001)
