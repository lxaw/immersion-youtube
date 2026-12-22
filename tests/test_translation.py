"""Local translation, readings and English YouTube caption alignment."""
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_translation
import server
from tests.bundle_check import request


class TranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.http.server_port
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def test_english_to_mandarin_with_readings(self):
        result = request(self.port, '/api/translate',
                         {'text': 'I like music.', 'source': 'en', 'target': 'zh'})
        self.assertEqual(result['language'], 'zh')
        self.assertIn('音乐', result['text'])
        self.assertEqual(''.join(t['text'] for t in result['tokens']), result['text'])
        for token in result['tokens']:
            if token['hanzi']:
                self.assertEqual(len(token['pinyin'].split()), len(token['text']))
            else:
                self.assertEqual(token['pinyin'], '')
        readings = {t['text']: t['pinyin'] for t in result['tokens'] if t['hanzi']}
        self.assertEqual(readings['音乐'], 'yīn yuè')

    def test_both_chinese_scripts_to_english(self):
        for text in ('我喜欢音乐。', '我喜歡音樂。'):
            with self.subTest(text=text):
                result = request(self.port, '/api/translate',
                                 {'text': text, 'source': 'zh', 'target': 'en'})
                self.assertEqual(result['language'], 'en')
                self.assertIn('music', result['text'].lower())

    def test_invalid_inputs(self):
        valid = {'source': 'en', 'target': 'zh', 'text': 'Hello'}
        for field, value in (('text', None), ('text', '  '), ('text', ['Hello']), ('text', 'x' * 5001),
                             ('source', 'ja'), ('target', 'ja'), ('target', 'en')):
            with self.subTest(field=field, value=str(value)[:12]):
                response = request(self.port, '/api/translate', {**valid, field: value}, expected=400)
                self.assertTrue(response['error'])
        self.assertTrue(request(self.port, '/api/translate', {}, expected=400)['error'])

    def test_missing_model(self):
        with patch.object(local_translation, 'translate', side_effect=FileNotFoundError):
            result = request(self.port, '/api/translate',
                             {'text': 'Hello', 'source': 'en', 'target': 'zh'}, expected=503)
            self.assertTrue(result['error'])


class CaptionReadingTests(unittest.TestCase):
    def test_word_readings_and_neutral_tone(self):
        readings = [('银行', 'yín háng'), ('的', 'de'), ('古典樂', 'gǔ diǎn yuè')]
        tokens = server.tokenize('银行的古典樂')
        self.assertEqual([(t['text'], t['pinyin']) for t in tokens], readings)
        for word, reading in readings:
            self.assertEqual(server.lookup(word)['pinyin'], reading)

    def test_english_track_pairs_only_nearby_mandarin_lines(self):
        original = [SimpleNamespace(start=1, duration=2, text='Hello.'),
                    SimpleNamespace(start=7, duration=2, text='Goodbye.')]
        translated = [SimpleNamespace(start=1.25, duration=2, text='你好。')]
        track = SimpleNamespace(language='English', language_code='en-US', is_generated=False,
                                is_translatable=True, fetch=Mock(return_value=original),
                                translation_languages=[SimpleNamespace(language_code=code)
                                                       for code in ('en', 'zh-Hant', 'zh-Hans')],
                                translate=Mock(return_value=SimpleNamespace(fetch=lambda: translated)))
        first, last = server.read_track([track], 'en')['cues']
        track.translate.assert_called_once_with('zh-Hans')
        self.assertEqual(first['text'], 'Hello.')
        self.assertEqual(first['translation'], '你好。')
        self.assertEqual(first['translationLanguage'], 'zh')
        self.assertEqual(last['text'], 'Goodbye.')
        self.assertEqual(last['translation'], '')


if __name__ == '__main__':
    unittest.main()
