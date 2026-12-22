"""Manual integration check using a public YouTube video and real local reader."""
from pathlib import Path
import sys
import threading
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
import caption_reader


def main(identifier):
    http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%s/?v=%s' % (http.server_port, server.video_id(identifier))
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(channel='chrome', headless=True,
                args=['--mute-audio','--auto-accept-this-tab-capture'])
            page = browser.new_page(viewport={'width':1366,'height':960})
            errors = []
            page.on('pageerror', lambda err:errors.append(str(err)))
            page.goto(url,wait_until='domcontentloaded')
            page.wait_for_selector('.cue .word rt:not(:empty)', state='attached', timeout=35000)
            page.wait_for_function('() => state.playerReady', timeout=14000)
            page.locator('.cue-time').first.click()
            page.wait_for_function('() => state.time > 1 && state.playing && state.active >= 0',timeout=18000)
            page.wait_for_timeout(500)
            page.locator('#current-subtitle .word').first.click()
            page.wait_for_selector('.entry-definitions', timeout=4000)
            print('Player, subtitle and dictionary:', page.locator('#time-display').inner_text(),
                  page.locator('.entry-hanzi').inner_text(), page.locator('.entry-pinyin').inner_text(),
                  page.locator('.entry-definitions').inner_text()[:60], flush=True)
            page.locator('#transcript-tab').click()
            page.screenshot(path='/private/tmp/immersion-live.png')
            page.locator('#caption-options').click()
            page.locator('#use-tab').click(timeout=4000)
            page.wait_for_function('() => !tabSession || !!tabSession.stop',timeout=7000)
            assert page.evaluate('!!tabSession?.stop'), page.locator('#transcript-status').inner_text()
            page.locator('#play-button').click()
            page.wait_for_function('() => state.playing',timeout=7000)
            page.mouse.move(10,10)
            page.wait_for_timeout(5200)
            with page.expect_response('**/api/ocr',timeout=6000) as recognition:
                page.wait_for_timeout(700)
            print('Live OCR', recognition.value.status, recognition.value.json(), flush=True)
            assert recognition.value.status == 200
            assert 'More videos' not in page.locator('#current-subtitle').inner_text()
            if '--seek' in sys.argv:
                page.evaluate('seek(72,true)')
                for _ in range(8):
                    page.wait_for_timeout(2000)
                    print('After seek',page.evaluate('[state.time,state.playing,state.cues.at(-1)?.start]'),flush=True)
                    if page.evaluate('state.cues.at(-1)?.start > 60'):break
            if errors: raise AssertionError(errors)
            page.evaluate('stopReader()')
            browser.close()
    finally:
        if caption_reader.reader:
            caption_reader.reader.stop.set()
            for _ in range(50):
                if not caption_reader.reader.running: break
                time.sleep(.1)
        http.shutdown()
        http.server_close()


if __name__ == '__main__':
    main(sys.argv[1])
