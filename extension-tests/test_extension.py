"""Run with .venv/bin/python extension-tests/test_extension.py using recent Chrome."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1] / 'extension'
EXTRACT = '(' + (ROOT / 'extract.js').read_text() + ')'
WATCH = 'https://www.youtube.com/watch?v=1234567890A'
APP = 'http://127.0.0.1:8766/'
LEGACY = """
<ytd-watch-metadata>
  <div id="description-inline-expander">
    <button id="expand" onclick="this.nextElementSibling.hidden=false">More</button>
    <ytd-video-description-transcript-section-renderer hidden>
      <button onclick="setTimeout(() => document.querySelector('section').hidden=false, 50)">顯示轉錄稿</button>
    </ytd-video-description-transcript-section-renderer>
  </div>
</ytd-watch-metadata>
<section hidden>
  <ytd-transcript-segment-renderer>
    <div class="segment-timestamp">0:02</div><span class="segment-text">你好</span>
  </ytd-transcript-segment-renderer>
  <ytd-transcript-segment-renderer>
    <span class="segment-timestamp">0:05</span><span class="segment-text">城市</span>
  </ytd-transcript-segment-renderer>
</section>
"""
RECEIVER = """
<div id="player-card"></div><div id="transcript-list"></div>
<script>
window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== window ||
      event.data?.type !== 'immersion:youtube-transcript') return;
  window.received = event.data;
  window.postMessage({type: 'immersion:transcript-received', videoId: event.data.videoId}, location.origin);
});
</script>
"""


class ExtensionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.context = cls.pw.chromium.launch_persistent_context(
            '', channel='chrome', headless=True, ignore_default_args=['--disable-extensions'],
            args=['--enable-unsafe-extension-debugging', '--disable-background-networking'])
        cls.addClassCleanup(cls.context.close)
        cls.context.set_default_timeout(6000)
        cls.session = cls.context.browser.new_browser_cdp_session()
        cls.extension = cls.session.send('Extensions.loadUnpacked', {'path': str(ROOT)})['id']

        def offline(route):
            if route.request.url == WATCH:
                route.fulfill(content_type='text/html; charset=utf-8', body=LEGACY)
            elif route.request.url == APP:
                route.fulfill(content_type='text/html; charset=utf-8', body=RECEIVER)
            elif route.request.url.startswith('chrome-extension:'):
                route.continue_()
            else:
                route.abort()
        cls.context.route('**/*', offline)

    def setUp(self):
        self.video = self.context.new_page()
        self.addCleanup(self.video.close)
        self.video.goto(WATCH)

    def click_action(self, extension=None):
        self.video.bring_to_front()
        tabs = self.session.send('Target.getTargets', {'filter': [{'type': 'tab'}]})['targetInfos']
        target = next(tab for tab in tabs if tab['url'] == WATCH)
        self.session.send('Extensions.triggerAction', {'id': extension or self.extension, 'targetId': target['targetId']})

    def test_real_action_creates_local_tab(self):
        # Chrome's tabs.create can navigate before Playwright intercepts the
        # first request. Give this case a disposable receiver on its own port.
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(RECEIVER.encode())

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http, TemporaryDirectory() as tmp:
            Thread(target=http.serve_forever, daemon=True).start()
            url = APP.replace('8766', str(http.server_port))
            folder = copytree(ROOT, Path(tmp) / 'extension')
            popup = folder / 'popup.js'
            popup.write_text(popup.read_text().replace(':8766', ':' + str(http.server_port)))
            extension = self.session.send('Extensions.loadUnpacked', {'path': str(folder)})['id']
            self.context.route(url, lambda route: route.continue_())
            try:
                # A background tab can be reported before its first URL commits.
                with self.context.expect_page(lambda page: page.url in ('', 'about:blank', url)) as pending:
                    self.click_action(extension)
                receiver = pending.value
                self.addCleanup(receiver.close)
                receiver.wait_for_url(url)
                receiver.wait_for_function('!!window.received')
                self.assertEqual(receiver.evaluate('window.received.cues[0].text'), '你好')
            finally:
                self.context.unroute(url)
                self.session.send('Extensions.uninstall', {'id': extension})
                http.shutdown()

    def test_real_action_transfers_to_local_tab(self):
        receiver = self.context.new_page()
        self.addCleanup(receiver.close)
        receiver.goto(APP)
        self.click_action()
        receiver.wait_for_function('!!window.received')
        data = receiver.evaluate('window.received')
        self.assertEqual(data['videoId'], '1234567890A')
        self.assertEqual(data['cues'], [
            {'start': 2, 'end': 5, 'text': '你好', 'translation': ''},
            {'start': 5, 'end': 10, 'text': '城市', 'translation': ''},
        ])
        receiver.wait_for_function('document.visibilityState === "visible"')

    def test_new_layout_duplicate_seconds_and_hidden_rows(self):
        self.video.set_content("""
          <div hidden><transcript-segment-view-model>0:12 unrelated</transcript-segment-view-model></div>
          <transcript-segment-view-model><span>1:02:03</span><span>今天</span></transcript-segment-view-model>
          <transcript-segment-view-model><span>1:02:03</span><span>你好</span></transcript-segment-view-model>
          <transcript-segment-view-model>1:02:07 新的一天</transcript-segment-view-model>
        """)
        result = self.video.evaluate(EXTRACT)
        self.assertEqual(result['cues'][0], {'start': 3723, 'end': 3727, 'text': '今天 你好', 'translation': ''})
        self.assertEqual(len(result['cues']), 2)

    def test_no_transcript_does_not_read_comments_or_description_timestamps(self):
        self.video.set_content('<button>0:44 Read more</button><div>1:45 Another chapter</div>')
        result = self.video.evaluate(EXTRACT, {'timeoutMs': 250})
        self.assertEqual(result['cues'], [])
        self.assertIn('Show transcript', result['error'])

    def test_navigation_during_extraction(self):
        self.video.evaluate("setTimeout(() => history.pushState({}, '', '/watch?v=abcdefghijk'), 75)")
        result = self.video.evaluate(EXTRACT)
        self.assertEqual(result['cues'], [])
        self.assertIn('changed', result['error'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
