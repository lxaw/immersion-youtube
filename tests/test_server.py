import json
import sys
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class SubtitleTests(unittest.TestCase):
    def test_certificates_do_not_depend_on_the_build_mac(self):
        missing = {'SSL_CERT_FILE': '/nonexistent', 'SSL_CERT_DIR': '/nonexistent'}
        server.tls_context.cache_clear()
        self.addCleanup(server.tls_context.cache_clear)
        with unittest.mock.patch.dict('os.environ', missing):
            self.assertGreater(server.tls_context().cert_store_stats()['x509_ca'], 50)

    def test_youtube_urls_and_untrusted_hosts(self):
        identifier = 'dQw4w9WgXcQ'
        for url in [identifier, 'https://youtu.be/' + identifier + '?t=3',
                    'https://www.youtube.com/watch?v=' + identifier + '&t=3',
                    'https://youtube.com/shorts/' + identifier,
                    'https://www.youtube-nocookie.com/embed/' + identifier]:
            self.assertEqual(server.video_id(url), identifier)
        for url in ['https://youtube.com.evil.example/watch?v=' + identifier,
                    'https://example.com/watch?v=' + identifier,
                    'file:///watch?v=' + identifier, 'bad', 'https://youtu.be/no']:
            with self.assertRaises(ValueError):
                server.video_id(url)

    def test_srt_unicode_tags_bom_and_sorting(self):
        text = '\ufeff2\r\n00:01:04,500 --> 00:01:07,000\r\n<b>你好</b> &amp; 世界\r\n第二行\r\n\r\n1\r\n00:00:01,000 --> 00:00:03,000\r\n早上好\r\n'
        cues = server.parse_subtitles(text)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]['start'], 1)
        self.assertEqual(cues[1]['start'], 64.5)
        self.assertEqual(cues[1]['text'], '你好 & 世界 第二行')

    def test_vtt_settings_and_invalid_cues(self):
        text = 'WEBVTT\n\nNOTE A note\n\ncue-1\n01:02.300 --> 01:04.500 align:start\n<c.green>城市</c>\n\n00:05.000 --> 00:04.000\ninvalid\n'
        cues = server.parse_subtitles(text)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0]['start'], 62.3)
        self.assertEqual(cues[0]['text'], '城市')
        self.assertEqual(server.parse_subtitles('not subtitles'), [])

    def test_real_dictionary_and_segmentation(self):
        result = server.lookup('城市')
        self.assertTrue(result['dictionaryReady'])
        self.assertTrue(any('city' in definition for entry in result['entries'] for definition in entry['definitions']))
        tokens = server.tokenize('今天我们去探索这座城市。')
        self.assertEqual(''.join(token['text'] for token in tokens), '今天我们去探索这座城市。')
        city = next(token for token in tokens if token['text'] == '城市')
        self.assertEqual(city['pinyin'], 'chéng shì')
        self.assertEqual(server.lookup('<script>')['entries'], [])


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = 'http://127.0.0.1:%s' % cls.http.server_port

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def test_api_and_static_app(self):
        with urllib.request.urlopen(self.base + '/api/health') as response:
            self.assertGreater(json.load(response)['dictionaryEntries'], 100000)
        with urllib.request.urlopen(self.base + '/') as response:
            self.assertIn(b'id="video-form"', response.read())
        request = urllib.request.Request(self.base + '/api/subtitles', data=json.dumps({'content': '1\n00:00:01,000 --> 00:00:03,000\nHello'}).encode(), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request) as response:
            self.assertEqual(json.load(response)['cues'][0]['text'], 'Hello')

    def test_invalid_urls_rejected_before_network_and_cross_origin_post(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(self.base + '/api/transcript?video=invalid')
        self.assertEqual(error.exception.code, 400)
        request = urllib.request.Request(self.base + '/api/subtitles', data=b'{}', headers={'Origin': 'https://other.example'})
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        self.assertEqual(error.exception.code, 403)


if __name__ == '__main__':
    unittest.main()
