"""Caption source selection and full-timeline guarantees, without YouTube requests."""
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
import caption_reader as reader


def track(code, generated, text):
    return SimpleNamespace(language='Chinese', language_code=code,
                           is_generated=generated, is_translatable=False,
                           fetch=Mock(return_value=[SimpleNamespace(start=2.75, duration=1.25, text=text)]))


class CaptionTrackTests(unittest.TestCase):
    def test_explicit_auto_can_select_same_language(self):
        manual = track('zh', False, 'creator')
        auto = track('zh', True, 'ASR')
        data = server.read_track([manual, auto], 'asr:zh')
        self.assertTrue(data['generated'])
        self.assertEqual(data['selector'], 'asr:zh')
        self.assertEqual([t['selector'] for t in data['tracks']], ['manual:zh', 'asr:zh'])
        self.assertEqual(data['cues'][0]['text'], 'ASR')
        manual.fetch.assert_not_called()
        self.assertEqual(server.read_track([manual], 'asr:zh')['cues'], [])

    def test_localized_creator_then_automatic(self):
        manual = track('zh-Hant', False, '創作')
        auto = track('cmn-Hans', True, '自动')
        tracks = [track('ja', False, 'other'), auto, manual]
        self.assertEqual(server.read_track(tracks, 'zh')['selector'], 'manual:zh-Hant')
        auto.fetch.assert_not_called()
        manual.fetch.return_value = []
        self.assertEqual(server.read_track(tracks, 'zh')['selector'], 'asr:cmn-Hans')
        manual.fetch.side_effect = RuntimeError('track unavailable')
        self.assertEqual(server.read_track(tracks, 'zh')['cues'][0]['text'], '自动')

    def test_translation_objects_and_failed_translation(self):
        source = track('zh', True, '清晨')
        source.is_translatable = True
        source.translation_languages = [SimpleNamespace(language_code='en', language='English')]
        source.translate = Mock(return_value=track('en', True, 'Morning'))
        self.assertEqual(server.read_track([source], 'zh')['cues'][0]['translation'], 'Morning')
        source.translate.side_effect = RuntimeError('unavailable')
        self.assertEqual(server.read_track([source], 'zh')['cues'][0]['text'], '清晨')

    def test_complete_player_track_replaces_partial(self):
        job = reader.CaptionReader('abcdefghijk', 8766, start=26)
        reader.add_line(job.saved, 'partial', 26, 29, 'picture')
        self.assertFalse(job.accept_track({'events': []}, True, 60))
        self.assertFalse(job.complete)
        self.assertTrue(job.accept_track({'events': [
            {'tStartMs': 500, 'segs': [{'utf8': 'hello'}]},
            {'tStartMs': 58200, 'segs': [{'utf8': 'world'}]}]}, True, 60))
        data = job.snapshot()
        self.assertTrue(data['complete'])
        self.assertEqual(data['coverage'], [[0, 60]])
        self.assertEqual(data['source'], 'youtube-auto')
        self.assertEqual([r['text'] for r in data['cues']], ['hello', 'world'])
        self.assertEqual(data['cues'][-1]['end'], 60)

    def test_full_scan_ignores_playhead_and_late_fragments(self):
        with TemporaryDirectory() as tmp, patch.object(reader, 'CACHE', Path(tmp)), \
             patch.object(reader, 'reader', None), patch.object(reader.threading.Thread, 'start'):
            job = reader.CaptionReader('abcdefghijk', 8766)
            job.duration = 200
            job.coverage = [[0, 10], [125, 200]]
            reader.add_line(job.cues, 'hello', 1, 5, 'picture')
            job.save()
            reader.control(job.identifier, 8766, 'full', position=150)
            self.assertAlmostEqual(reader.reader.start, 9.75)
            self.assertFalse(reader.reader.complete)
            data = reader.control(job.identifier, 8766, 'restart', position=0)
            self.assertEqual(data['coverage'], [])
            self.assertEqual(data['position'], 0)

    def test_resume_keeps_original_line_start(self):
        job = reader.CaptionReader('abcdefghijk', 8766)
        reader.add_line(job.saved, '你好', 22, 26, 'picture')
        reader.add_line(job.cues, '你好', 25.5, 27, 'picture')
        self.assertEqual([(r['start'], r['end']) for r in job.snapshot()['cues']], [(22, 27)])
        self.assertEqual(len(job.snapshot()['cues']), 1)


if __name__ == '__main__':
    unittest.main()
