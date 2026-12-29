"""Integration checks in installed Chrome. Requires: pip install playwright."""
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = 'http://127.0.0.1:18766'
OUTPUT = Path(os.environ.get('IMMERSION_SCREENSHOTS', ROOT / 'screenshots'))
OUTPUT.mkdir(exist_ok=True)


def check_reader_resume_and_files(page):
    actions = []
    partial = dict(cues=[{'start':60, 'end':64, 'text':'已保存'}], coverage=[[60,80]], position=80,
                   duration=100, complete=False, running=False, source='picture', job='scan')

    def blocked(route):
        actions.append('direct')
        route.fulfill(status=429, json={'error':'Rate limit', 'reason':'blocked'})

    def reader(route):
        payload = route.request.post_data_json
        action = payload['action']
        actions.append(action)
        result = partial.copy()
        if action == 'full':
            assert payload['position'] == 0
            if actions.count('full') == 1:
                result.update(error='Playback stopped before the end.')
            else:
                result.update(complete=True, source='youtube-auto', position=100)
        elif action == 'restart':
            assert payload['mode'] == 'speech' and payload['position'] == 0
            result.update(error='Audio is unavailable.')
        elif action == 'status':
            assert payload['job'] == 'file'
            result.update(complete=True, source='speech', job='file', duration=4000, position=4000,
                          cues=[{'start':3599.9997, 'end':3602.125, 'text':'本地音频'}])
        route.fulfill(json=result)

    def local_media(route):
        assert route.request.headers['x-immersion-session'] == 'test-session'
        assert route.request.post_data_json == {'video':'dQw4w9WgXcQ', 'path':'/test/movie.mp4', 'mode':'speech'}
        actions.append('file')
        route.fulfill(json=dict(partial, running=True, job='file', phase='Reading file'))

    def wait_status(text):
        page.wait_for_function("t=>document.querySelector('#transcript-status').textContent.includes(t)",
                               arg=text, timeout=4500)

    page.route('**/api/transcript?*', blocked)
    page.route('**/api/reader', reader)
    page.route('**/api/local-media', local_media)
    page.locator('#video-form button').click()
    wait_status('Playback stopped')
    assert actions == ['cached', 'direct', 'full']
    assert '20%' in page.locator('#transcript-status').inner_text()
    assert page.locator('.cue').evaluate("row=>row.subtitle.text") == '已保存'
    page.locator('#full-subtitles').click()
    wait_status('auto-generated')
    assert '100%' in page.locator('#transcript-status').inner_text()
    assert page.locator('#save-srt').inner_text() == 'Save SRT'
    page.locator('#caption-options').click()
    page.locator('#reader-mode').select_option('speech')
    page.locator('#read-here').click()
    wait_status('Audio is unavailable')
    assert actions[-2:] == ['full', 'restart']

    # Simulate the native file dialogs, including cancelling the first choice.
    page.evaluate("""() => {
        window.immersionSession='test-session';
        window.webkit={messageHandlers:{
            chooseMedia:{postMessage:async()=>window.chosenFile || null},
            saveFile:{postMessage:async payload=>{window.nativeExport=payload;return true;}}
        }};
    }""")
    page.locator('#caption-options').click()
    page.locator('#choose-media').click()
    assert page.locator('#captions-dialog').is_visible()
    assert actions[-1] == 'restart'
    page.evaluate("window.chosenFile='/test/movie.mp4'")
    page.locator('#choose-media').click()
    wait_status('Reading file')
    wait_status('100%')
    assert actions[-2:] == ['file', 'status']
    page.locator('#save-srt').click()
    assert page.evaluate('nativeExport.name') == 'dQw4w9WgXcQ.srt'
    assert page.evaluate('nativeExport.text') == '1\n01:00:00,000 --> 01:00:02,125\n本地音频\n'


def main():
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen([sys.executable, str(ROOT / 'server.py'), '--port', '18766'], stdout=log, stderr=log)
        try:
            for _ in range(60):
                try:
                    urllib.request.urlopen(BASE + '/api/health', timeout=1)
                    break
                except Exception:
                    if process.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read().decode())
                    time.sleep(.1)
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless=True)
                context = browser.new_context(viewport={'width':1440,'height':1050}, device_scale_factor=1)
                # WebKit elements have a boolean 'cue' property, so it cannot hold a subtitle.
                context.add_init_script('''Object.defineProperty(HTMLElement.prototype, 'cue', {
                    get() { return this.hasAttribute('cue'); },
                    set(value) { this.toggleAttribute('cue', !!value); }
                });''')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(BASE)
                assert page.locator('.cue').count() == 0
                page.evaluate('window.immersion.focusURL()')
                assert page.locator('#video-url').evaluate('el=>document.activeElement===el')
                page.get_by_role('button', name='Load sample transcript').click()
                page.wait_for_function("document.querySelector('.word rt')?.textContent.length > 0")
                page.screenshot(path=str(OUTPUT / 'desktop.png'), full_page=True)
                assert page.locator('.cue').count() == 12
                page.wait_for_timeout(450)
                assert page.locator('#play-button').get_attribute('aria-label') == 'Pause'
                assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == 'dark'
                assert page.evaluate("['mā','má','mǎ','mà','ma','nǚ','lu:4'].map(toneNumber)") == [1,2,3,4,5,3,4]
                assert page.evaluate("""() => [1,2,3,4].map(n=>getComputedStyle(
                    document.querySelector('.cue [data-tone="'+n+'"]')).color)""") == [
                    'rgb(224, 49, 49)','rgb(232, 131, 12)','rgb(47, 158, 68)','rgb(25, 113, 194)']
                row = page.locator('.cue').first
                assert row.locator('.cue-translation').is_hidden()
                row.locator('.line-toggle').click()
                assert 'explore' in row.locator('.cue-translation').inner_text()
                assert 'explore' in page.locator('#current-translation').inner_text()
                assert not page.evaluate('state.playing')
                page.screenshot(path=str(OUTPUT / 'line.png'))
                page.locator('#line-toggle').click()
                assert row.locator('.cue-translation').is_hidden()
                page.locator('#pinyin-toggle').click()
                assert row.locator('rt').first.is_hidden() and row.locator('[data-tone]').first.is_visible()
                page.locator('#pinyin-toggle').click()
                page.locator('#translation-toggle').click()
                assert page.locator('.cue-translation:visible').count()==12
                page.locator('#translation-toggle').click()
                row.locator('.cue-time').click()
                assert page.evaluate('state.playing') and row.locator('.cue-translation').is_hidden()
                page.locator('#subtitle-search').fill('no matching subtitle')
                assert page.locator('#no-matches').is_visible()
                page.locator('#subtitle-search').fill('城市')
                assert page.locator('.cue:visible').count() == 2
                # The SRT contains the whole transcript, even during a search.
                with page.expect_download() as download_info:
                    page.locator('#save-srt').click()
                subtitles = download_info.value
                assert subtitles.suggested_filename == 'immersion.srt'
                sample_srt = Path(subtitles.path()).read_text()
                assert sample_srt.count(' --> ') == 12
                assert '00:00:00,000 --> 00:00:05,800\n今天我们一起去探索这座城市。' in sample_srt
                page.locator('#subtitle-search').fill('')
                assert page.locator('.cue:visible').count() == 12
                page.locator('#transcript-list [data-word="城市"]').first.click()
                page.wait_for_selector('.entry-definitions')
                assert page.locator('.entry-definitions').inner_text().find('city') >= 0
                assert page.locator('#play-button').get_attribute('aria-label') == 'Play'
                page.locator('#save-word-button').click()
                assert page.locator('#nav-count').inner_text() == '1'
                page.screenshot(path=str(OUTPUT / 'dictionary.png'), full_page=True)
                page.locator('[data-view="vocabulary"]').click()
                assert page.locator('.saved-card').count() == 1
                page.locator('#vocabulary-search').fill('no-matching-word')
                assert page.locator('.saved-card').count() == 0
                page.locator('#vocabulary-search').fill('city')
                assert page.locator('.saved-card').count() == 1
                with page.expect_download() as download_info:
                    page.locator('#export-button').click()
                download = download_info.value
                downloaded = Path(download.path()).read_text()
                assert '#notetype:Basic' in downloaded and '城市' in downloaded
                page.evaluate("""() => {
                    window.webkit = {messageHandlers:{saveFile:{postMessage: async payload => {
                        window.nativeExport=payload;
                        return true;
                    }}}};
                }""")
                page.locator('#export-button').click()
                assert page.evaluate('nativeExport.name') == 'immersion-vocabulary.tsv'
                assert page.evaluate('nativeExport.text') == downloaded
                page.reload()
                page.locator('[data-view="vocabulary"]').click()
                assert page.locator('.saved-card').count() == 1
                page.locator('[data-view="watch"]').click()
                page.locator('#subtitle-file').set_input_files({'name':'test.srt','mimeType':'text/plain','buffer':'1\n00:00:01,000 --> 00:00:03,000\n你好世界\n\n2\n00:00:05,000 --> 00:00:07,000\n我们去城市'.encode()})
                page.wait_for_function("document.querySelectorAll('.cue').length === 2")
                assert 'test.srt' in page.locator('#transcript-status').inner_text()
                page.locator('#listening-toggle').click()
                assert page.locator('body').evaluate("el=>el.classList.contains('listening')")
                assert page.locator('.cue-text').first.evaluate("el=>getComputedStyle(el).visibility") == 'hidden'
                page.locator('#listening-toggle').click()
                page.locator('#help-button').click()
                assert page.locator('#shortcuts-dialog').is_visible()
                page.keyboard.press('Escape')
                page.locator('#subtitle-file').set_input_files({
                    'name':'mixed.srt','mimeType':'text/plain',
                    'buffer':'1\n00:00:00,000 --> 00:00:04,000\nI like music.\n\n2\n00:00:05,000 --> 00:00:08,000\n我喜歡音樂。'.encode()})
                page.wait_for_function("state.cues[0].text==='I like music.'")
                page.locator('.cue-text').first.click()
                translated=page.locator('.cue-translation [data-word="音乐"]')
                translated.wait_for(timeout=8000)
                assert translated.locator('.tone-char').evaluate_all("els=>els.map(e=>e.dataset.tone)")==['1','4']
                translated.click()
                page.wait_for_selector('.entry-definitions')
                assert 'I like music.' in page.locator('.entry-context').inner_text()
                page.locator('#transcript-tab').click()
                page.locator('.cue .line-toggle').last.click()
                page.wait_for_function("document.querySelectorAll('.cue-translation')[1].textContent.toLowerCase().includes('music')")
                page.screenshot(path=str(OUTPUT / 'bilingual.png'))

                # Exercise actual player integration against the official API interface.
                # Network-independent fixture simulates player events and captions, never the dictionary.
                page.add_init_script('''
                  window.__playerTime=0;window.__playerInstance=null;
                  window.YT={PlayerState:{PLAYING:1,PAUSED:2,ENDED:0},Player:class {
                    constructor(id,options){this.options=options;this.events=options.events;window.__playerInstance=this;setTimeout(()=>this.events.onReady({target:this}),10);}
                    getCurrentTime(){return window.__playerTime;}
                    seekTo(t){window.__playerTime=t;}
                    playVideo(){this.events.onStateChange({data:1});}
                    pauseVideo(){this.events.onStateChange({data:2});}
                    setPlaybackRate(rate){this.rate=rate;}
                    destroy(){}
                  }};
                ''')
                page.route('**/api/metadata?*', lambda route: route.fulfill(json={'title':'Browser integration video','author_name':'Test channel'}))
                reader_actions = []
                def local_reader(route):
                    action = route.request.post_data_json['action']
                    reader_actions.append(action)
                    result = {'cues':[], 'position':0, 'source':'starting', 'running':action in ('full','status','restart'), 'job':'fixture'}
                    if action=='status':
                        result.update(cues=[{'text':'古典樂在電影裡有一種奇異的力量。','start':1,'end':5,'translation':''}],
                                      position=5, source='picture',duration=40,coverage=[[0,5],[30,35]])
                    route.fulfill(json=result)
                page.route('**/api/reader', local_reader)
                languages=[]
                def youtube_track(route):
                    language=urllib.parse.parse_qs(urllib.parse.urlsplit(route.request.url).query)['lang'][0]
                    languages.append(language)
                    auto=language.startswith('asr:')
                    tracks=[{'code':'zh-Hans','name':'Chinese (Simplified)','generated':generated,
                             'selector':('asr:' if generated else 'manual:')+'zh-Hans'} for generated in (False,True)]
                    cues=[{'start':0,'end':2,'text':'你好世界','translation':'Hello world'},
                          {'start':3,'end':5,'text':'探索城市','translation':'Explore the city'}]
                    if auto:
                        cues=[{'start':0,'end':2,'text':'你好','translation':''}]
                    route.fulfill(json={'cues':cues,'tracks':tracks,'language':'zh-Hans','generated':auto,
                                        'selector':tracks[int(auto)]['selector']})
                page.route('**/api/transcript?*', youtube_track)
                page.reload()
                page.locator('#video-url').fill('https://www.youtube.com/watch?v=dQw4w9WgXcQ')
                page.locator('#video-form button').click()
                page.wait_for_function("document.querySelector('#video-title').textContent === 'Browser integration video'")
                page.wait_for_function("document.querySelectorAll('.cue').length === 2")
                assert languages == ['zh']
                assert page.locator('#caption-language').input_value() == 'manual:zh-Hans'
                assert page.locator('#full-subtitles').is_hidden()
                assert page.locator('#save-srt').is_visible()
                page.locator('#caption-options').click()
                assert page.locator('#choose-media').is_hidden()
                page.locator('#auto-track').click()
                page.wait_for_function("document.querySelectorAll('.cue').length === 1")
                assert languages[-1] == 'asr:zh'
                assert page.locator('#caption-language').input_value() == 'asr:zh-Hans'
                page.locator('#caption-language').select_option('manual:zh-Hans')
                page.wait_for_function("document.querySelectorAll('.cue').length === 2")
                assert languages[-1] == 'manual:zh-Hans'
                page.wait_for_timeout(200)
                # Check a narrow Mac window with the full set of caption controls.
                for width, height in ((720, 700), (899, 660), (1024, 700), (1152, 725)):
                    page.set_viewport_size({'width':width,'height':height})
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    assert page.locator('#video-url').evaluate('el=>el.getBoundingClientRect().width>180')
                    assert page.locator('#player-card').evaluate('el=>el.clientWidth===document.querySelector(".study-controls").offsetWidth')
                    assert page.locator('#transcript-list').evaluate('el=>el.clientWidth>=280')
                page.set_viewport_size({'width':1440,'height':1050})
                page.locator('#previous-button').click()
                page.wait_for_function("document.querySelector('.cue.active')?.dataset.index === '0'")
                page.locator('#next-button').click()
                page.wait_for_function("window.__playerTime === 3")
                # Silence between lines must not jump to the beginning.
                for time_in_gap, button in ((2.5, 'next'), (5.5, 'previous'), (5.5, 'replay')):
                    page.evaluate('t=>window.__playerTime=t', time_in_gap)
                    page.wait_for_function("!document.querySelector('.cue.active')")
                    page.locator(f'#{button}-button').click()
                    page.wait_for_function("window.__playerTime === 3",timeout=3000)
                page.locator('#loop-button').click()
                page.evaluate('window.__playerTime=5.1')
                page.wait_for_function('window.__playerTime === 3')
                # Importing subtitles must keep the existing YouTube event handlers valid.
                page.locator('#subtitle-file').set_input_files({'name':'replacement.vtt','mimeType':'text/vtt','buffer':b'WEBVTT\n\n00:03.000 --> 00:06.000\nhello'})
                page.wait_for_function("document.querySelectorAll('.cue').length === 1")
                page.evaluate('window.__playerInstance.events.onStateChange({data:2})')
                page.wait_for_function("document.querySelector('#play-button').getAttribute('aria-label') === 'Play'")
                page.locator('[data-view="history"]').click()
                assert page.locator('.history-card').count() == 1
                assert 'Browser integration video' in page.locator('.history-card').inner_text()

                # API failure has a usable import fallback, without sample caption leakage.
                page.route('**/api/transcript?*',lambda route:route.fulfill(status=502,json={'error':'YouTube blocked caption requests. Import subtitles instead.'}))
                page.locator('[data-view="watch"]').click()
                page.locator('#caption-options').click()
                page.locator('#auto-track').click()
                page.wait_for_function("document.querySelector('#transcript-status').textContent.includes('Current subtitles kept')")
                assert 'hello' in page.locator('.cue-text').inner_text()
                page.locator('#video-form button').click()
                page.wait_for_selector('#empty-import')
                assert page.locator('.cue').count() == 0
                page.wait_for_selector('.cue [data-word="古典樂"]',timeout=5000)
                assert reader_actions[-2:] == ['full','status']
                assert '25%' in page.locator('#transcript-status').inner_text()
                assert 'partial' in page.locator('#save-srt').inner_text()
                with page.expect_download() as partial_download:
                    page.locator('#save-srt').click()
                assert partial_download.value.suggested_filename.endswith('-partial.srt')
                page.locator('.cue [data-word="古典樂"]').click()
                page.wait_for_selector('.entry-definitions')
                assert 'classical music' in page.locator('.entry-definitions').inner_text()
                page.locator('#transcript-tab').click()
                page.locator('#caption-options').click()
                page.locator('#pasted-transcript').fill('missing time')
                page.locator('#paste-form button[type="submit"]').click()
                page.wait_for_function("document.querySelector('#paste-error').innerText.includes('timestamps')",timeout=3000)
                page.locator('#pasted-transcript').fill('0:02\n你好世界\n0:07 這是另一行')
                page.locator('#paste-form button[type="submit"]').click()
                page.wait_for_function("document.querySelectorAll('.cue').length === 2")
                page.wait_for_timeout(1300)
                assert 'Pasted transcript' in page.locator('#transcript-status').inner_text()
                assert '0:07' in page.locator('.cue-time').last.inner_text()
                page.evaluate("""() => {
                    window.addEventListener('message', e=>{if(e.data?.type==='immersion:transcript-received')window.ack=e.data.videoId;});
                    window.postMessage({type:'immersion:youtube-transcript',videoId:'dQw4w9WgXcQ',
                        cues:[{start:6,end:9,text:'音樂'}]},location.origin);
                }""")
                page.wait_for_function("window.ack==='dQw4w9WgXcQ'")
                assert page.locator('.cue').count() == 1
                # Per-character ruby inserts pinyin between glyphs in innerText.
                page.wait_for_selector('.cue-text [data-word="音樂"] .tone-char')
                assert page.locator('.cue-text .tone-char').all_text_contents()==['音','樂']
                check_reader_resume_and_files(page)

                mobile = browser.new_context(viewport={'width':390,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True)
                mobile_page=mobile.new_page()
                mobile_page.goto(BASE)
                mobile_page.locator('#sample-button').click()
                mobile_page.wait_for_function("document.querySelector('.word rt')?.textContent.length > 0")
                assert mobile_page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                assert mobile_page.locator('#sample-button').evaluate('el=>el.getBoundingClientRect().bottom <= document.querySelector("#player-card").getBoundingClientRect().bottom')
                mobile_page.screenshot(path=str(OUTPUT / 'mobile.png'), full_page=True)
                mobile_page.locator('#transcript-list [data-word="城市"]').first.click()
                mobile_page.wait_for_selector('#save-word-button')
                assert mobile_page.locator('#dictionary-result').is_visible()
                assert not errors, errors
                print('PASS: dictionary, playback, import, vocabulary, Anki, history, track switching, partial scans, file bridge, SRT, shortcuts, and mobile layout.')
                browser.close()
        finally:
            process.terminate()
            process.wait(timeout=5)


if __name__ == '__main__':
    main()
