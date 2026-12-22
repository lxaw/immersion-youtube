from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import caption_reader as cr
import server


class ReaderTests(unittest.TestCase):
    def test_traditional_classical_music(self):
        line = '古典樂在電影裡有一種奇異的力量。'
        tokens = server.tokenize(line)
        self.assertEqual(''.join(t['text'] for t in tokens), line)
        self.assertEqual(tokens[0]['text'], '古典樂')
        self.assertEqual(tokens[0]['pinyin'], 'gǔ diǎn yuè')
        self.assertIn('電影', [t['text'] for t in tokens])
        self.assertTrue(all(server.lookup(t['text'])['entries'] for t in tokens if t['hanzi']))

    def test_duplicate_frames_and_silent_music(self):
        rows = []
        cr.add_line(rows, '。', 0, 4, 'speech')
        cr.add_line(rows, '這是一首古典樂曲。', 6, 7, 'picture')
        cr.add_line(rows, '這是一首古典樂曲。', 6.5, 7.5, 'picture')
        cr.add_line(rows, '第二首', 7.2, 8, 'picture')
        self.assertEqual([(c['start'],c['end']) for c in rows], [(6,7.2),(7.2,8)])

    def test_restore_and_read_another_portion(self):
        with TemporaryDirectory() as tmp, patch.object(cr,'CACHE',Path(tmp)):
            original=cr.CaptionReader('abcdefghijk',8766)
            original.position=28
            cr.add_line(original.cues,'春天',10,14,'picture')
            original.save()
            resumed=cr.CaptionReader(original.identifier,8766)
            resumed.restore()
            self.assertEqual(resumed.position,28)
            resumed.start=90
            resumed.position=95
            resumed.saved,resumed.cues=resumed.cues,[]
            cr.add_line(resumed.cues,'城市',91,93,'speech')
            resumed.save()
            restored=cr.CaptionReader(original.identifier,8766)
            restored.restore()
            self.assertEqual([c['text'] for c in restored.cues], ['春天','城市'])
            self.assertEqual(restored.coverage, [[0,28],[90,95]])
            self.assertFalse(restored.complete)

    def test_cc_track_boundaries(self):
        cues=cr.parse_track({'events':[
            {'tStartMs':0,'dDurationMs':4500,'segs':[{'utf8':'今'},{'utf8':'天'}]},
            {'tStartMs':2300,'segs':[{'utf8':'\n'}]},
            {'tStartMs':3000,'dDurationMs':2000,'segs':[{'utf8':'明天'}]}
        ]})
        self.assertEqual([(row['text'],row['start'],row['end']) for row in cues],
                         [('今天',0,3),('明天',3,5)])

    def test_bad_input_never_opens_a_reader(self):
        for bad in ('../bad-path','http://not-youtube.example/', 'bad'):
            with self.assertRaises(ValueError):
                cr.control(bad,8766,'start')
        with self.assertRaises(ValueError):
            cr.control('abcdefghijk',8766,'start',position=float('nan'))
