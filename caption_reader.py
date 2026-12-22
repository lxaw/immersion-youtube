"""Read captions from a standard muted embed locally, retaining only timed text."""
import base64
import difflib
import html
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import local_asr
import local_ocr
import native_captions
import media_batch

ROOT = Path(__file__).resolve().parent
CACHE = Path(os.environ.get('IMMERSION_DATA_DIR', ROOT / 'data')) / 'captions'
CHROME = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
VIDEO = re.compile(r'[a-zA-Z0-9_-]{11}')
LOCK = threading.Lock()
PLAYBACK = threading.Lock()
reader = None


def parse_track(payload):
    """JSON3 sometimes splits a single auto-caption into several runs."""
    rows = []
    for event in payload.get('events', []):
        text = html.unescape(''.join(segment.get('utf8', '') for segment in event.get('segs', []))).strip()
        if not text or 'tStartMs' not in event:
            continue
        start = event['tStartMs'] / 1000
        end = start + (event.get('dDurationMs') or 4000) / 1000
        if rows:
            rows[-1]['end'] = min(rows[-1]['end'], start)
        rows.append(dict(text=text.replace('\n', ' '), start=start, end=end, translation=''))
    return [row for row in rows if row['end'] > row['start']]


def add_line(cues, text, start, end, source):
    text = ' '.join(text.split())
    if not any(char.isalnum() for char in text) or end <= start:
        return
    last = cues[-1] if cues else None
    if last and source in ('picture', 'youtube') and last['source'] == source and start <= last['end'] + .55:
        # One noisy frame should not create an extra line.
        if (text == last['text'] or (source == 'picture' and (
                difflib.SequenceMatcher(None, text, last['text']).ratio() >= .89 or
                (len(text) > 5 and text in last['text'] and start < last['end'])))):
            last['end'] = round(end, 2)
            if len(text) > len(last['text']):
                last['text'] = text
            return
    if last and start < last['end']:
        start = max(start, last['start'] + .01)
        last['end'] = round(start, 2)
    if end > start:
        cues.append(dict(start=round(start, 2), end=round(end, 2), text=text,
                         translation='', source=source))


class CaptionReader:
    def __init__(self, identifier, port, start=0, mode='auto'):
        if not VIDEO.fullmatch(identifier) or mode not in ('auto', 'speech', 'picture'):
            raise ValueError('Choose a YouTube video and a supported caption source.')
        self.identifier, self.start, self.port, self.mode = identifier, start, port, mode
        self.job = uuid.uuid4().hex
        self.cues = []
        self.saved = []
        self.coverage = []
        self.complete = False
        self.position = start
        self.duration = 0
        self.title = ''
        self.running = False
        self.error = ''
        self.source = 'starting'
        self.phase = ''
        self.local_file = None
        self.keep_complete_cache = False
        self.stop = threading.Event()
        self.last_poll = time.monotonic()
        self.cache = CACHE / (identifier + '.json')
        self.lock = threading.RLock()

    def accept_track(self, payload, generated, duration):
        """Use a complete YouTube JSON3 response in place of any partial scan."""
        if self.mode != 'auto' or not 0 < duration < 604800:
            return False
        try:
            cues = parse_track(payload)
            if not cues or any(not 0 <= row['start'] < duration or
                               not math.isfinite(row['end']) or len(row['text']) > 5000 for row in cues):
                return False
        except (AttributeError, ValueError, TypeError, OverflowError):
            return False
        with self.lock:
            self.source = 'youtube-auto' if generated else 'youtube'
            for row in cues:
                row.update(source=self.source, end=min(duration, row['end']))
            self.cues, self.saved = cues, []
            self.coverage = [[0, duration]]
            self.position = self.duration = duration
            self.complete = True
        return True

    def restore(self):
        try:
            data = json.loads(self.cache.read_text())
            if data.get('video') == self.identifier and data.get('version') == 1 and data['cues']:
                # Timings and text in a saved transcript are already normalized.
                # Re-merging on restore would lose adjacent repeated lines.
                self.cues, self.complete = data['cues'], data['complete']
                self.position, self.duration = data['position'], data['duration']
                self.start = self.position
                self.coverage = data.get('coverage', [[0, self.position]])
                self.title, self.source = data['title'], data['source']
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def ranges(self):
        spans = list(self.coverage)
        if self.position > self.start:
            spans.append([self.start, self.position])
        merged = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1] + .75:
                merged[-1][1] = max(end, merged[-1][1])
            else:
                merged.append([start, end])
        return merged

    def snapshot(self):
        with self.lock:
            rows = list(self.saved)
            fresh = [dict(cue) for cue in self.cues]
            if rows and fresh:
                left, right = fresh[0]['start'], fresh[-1]['end']
                before = [row for row in rows if row['end'] <= left]
                after = [row for row in rows if row['start'] >= right]
                # At a resume point the first new frame may repeat the last line.
                # Preserve its original timestamp or trim it to meet the new line.
                for row in rows:
                    if row['start'] < left < row['end']:
                        if row['text'] == fresh[0]['text']:
                            fresh[0]['start'] = row['start']
                        else:
                            before.append(dict(row, end=left))
                rows = before + after
            rows = sorted(rows + fresh, key=lambda c: c['start'])
            return dict(version=1, video=self.identifier, job=self.job, complete=self.complete,
                        cues=[dict(cue) for cue in rows], count=len(rows), coverage=self.ranges(),
                        position=self.position, duration=self.duration, title=self.title,
                        source=self.source, phase=self.phase, running=self.running, error=self.error)

    def save(self):
        if self.keep_complete_cache and not self.complete:
            return
        if not self.cues and not self.saved:
            return
        CACHE.mkdir(parents=True, exist_ok=True)
        with self.lock:
            temp = self.cache.with_suffix('.tmp')
            temp.write_text(json.dumps(self.snapshot(), ensure_ascii=False))
            os.replace(temp, self.cache)

    def read(self):
        if self.local_file:
            self.phase = 'Reading file'
            save_time = 0
            def progress(position, duration, text, start, end, source):
                nonlocal save_time
                if self.duration and abs(self.duration - duration) > max(4, duration*.01):
                    raise ValueError('The recording length differs from this video. Choose the matching file.')
                with self.lock:
                    self.position, self.duration = position, duration
                    if text:
                        add_line(self.cues, text, start, end, source)
                        self.source = source
                if position - save_time >= 15:
                    self.save()
                    save_time = position
            duration = media_batch.scan_file(self.local_file, self.mode, 0, self.stop, progress)
            self.complete = not self.stop.is_set() and self.position >= duration - .01 and bool(self.cues)
            return
        if native_captions.HELPER.is_file():
            return native_captions.scan(self, add_line)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as engine:
            options = dict(headless=True, args=['--mute-audio'])
            if CHROME.exists():
                options['executable_path'] = str(CHROME)
            browser = engine.chromium.launch(**options)
            try:
                page = browser.new_page(viewport={'width':1120, 'height':630})
                self.stream(page)
            finally:
                browser.close()

    def stream(self, page):
        track = []
        def on_response(response):
            url = urlsplit(response.url)
            if (self.mode != 'auto' or not url.path.endswith('/timedtext') or
                    url.hostname not in ('www.youtube.com', 'www.youtube-nocookie.com') or response.status != 200):
                return
            params = parse_qs(url.query)
            if params.get('v') != [self.identifier] or not params.get('lang', [''])[0].startswith('zh'):
                return
            try:
                if 'sq' not in params and 'tlang' not in params:
                    track[:] = [response.json(), params.get('kind') == ['asr']]
            except Exception:
                # The player may receive an empty body or a different format.
                pass
        page.on('response', on_response)
        page.goto('http://127.0.0.1:%d/reader.html?v=%s' % (self.port, self.identifier),
                  wait_until='domcontentloaded', timeout=12000)
        picture = self.mode != 'speech' and local_ocr.available()
        audio = self.mode != 'picture' and local_asr.available()
        saved_at = self.position
        last_image = last_text = -100
        speed = 1.25 if picture else 1
        options = dict(audio=audio, picture=picture, start=self.start, speed=speed)
        last_progress = time.monotonic()
        while not self.stop.is_set() and time.monotonic() - self.last_poll < 45:
            if track and self.duration:
                if self.accept_track(*track, self.duration):
                    return
                track.clear()
            if time.monotonic() - last_progress > 18:
                self.error = 'The local player could not continue. Try again or paste a transcript.'
                return
            frame = next((frame for frame in page.frames if frame.url.startswith(
                'https://www.youtube-nocookie.com/embed/' + self.identifier)), None)
            if not frame:
                page.wait_for_timeout(200)
                continue
            sample = frame.evaluate((ROOT / 'reader_frame.js').read_text(), options)
            if not sample:
                page.wait_for_timeout(250)
                continue
            t = sample['time']
            self.duration = sample['duration']
            if sample.get('ended'):
                self.position = self.duration
                spans = self.ranges()
                self.complete = len(spans) == 1 and spans[0][0] < 1
                return
            if t <= self.position:
                page.wait_for_timeout(200)
                continue
            self.title = sample['title'].removesuffix(' - YouTube')
            last_progress = time.monotonic()
            if self.source == 'starting':
                self.source = 'scanning'
            if sample.get('pictureError'):
                options['picture'] = False
            if sample.get('audioError'):
                options['audio'] = False
            if not options['picture'] and not options['audio']:
                self.error = 'Local recognition is unavailable. Paste a transcript or import subtitles.'
                return
            if sample.get('image') and t - last_image >= .35:
                last_image = t
                try:
                    text = local_ocr.read_frame(base64.b64decode(sample['image']))
                except (RuntimeError, ValueError, OSError):
                    options['picture'] = False
                    text = ''
                if any(char.isalnum() for char in text):
                    with self.lock:
                        add_line(self.cues, text, max(0, t - .23), t + .55, 'picture')
                        last_text = t
                        self.source = 'picture'
            if sample.get('audio') and last_text < sample['audioStart'] - .5:
                try:
                    text = local_asr.transcribe(base64.b64decode(sample['audio']))
                except (RuntimeError, ValueError, OSError):
                    options['audio'] = False
                    text = ''
                if any(char.isalnum() for char in text):
                    with self.lock:
                        add_line(self.cues, text, sample['audioStart'], t, 'speech')
                        self.source = 'speech'
            self.position = t
            if t - saved_at >= 7:
                self.save()
                saved_at = t
            page.wait_for_timeout(280)

    def run(self):
        try:
            with PLAYBACK:
                if not self.stop.is_set():
                    self.read()
                if self.complete and not (self.cues or self.saved):
                    self.complete = False
                    self.error = 'No readable Chinese lines or Mandarin speech were found.'
        except ValueError as exc:
            self.error = str(exc)
        except Exception as exc:
            print('Subtitle reader stopped:', type(exc).__name__, str(exc)[:180], flush=True)
            self.error = 'The local player could not read this video. Try again or paste a transcript.'
        finally:
            with self.lock:
                self.running = False
                self.phase = ''
                self.save()

def first_missing(spans, duration):
    cursor = 0
    for left, right in sorted(spans):
        if left > cursor + .75:
            break
        cursor = max(cursor, right)
    return 0 if duration and cursor >= duration - .5 else cursor


def control(identifier, port, command, mode='auto', position=0, job=None, local_file=None):
    """One local browser at a time. A closed page stops renewing the job."""
    global reader
    if command not in ('start', 'status', 'stop', 'restart', 'cached', 'full', 'file') or not math.isfinite(position) or not 0 <= position <= 604800:
        raise ValueError('Unknown subtitle action.')
    with LOCK:
        current = reader if reader and reader.identifier == identifier else None
        if command == 'stop':
            if current and job == current.job:
                current.stop.set()
            return {'stopped': True}
        if command in ('status', 'cached'):
            if current:
                if command == 'status':
                    current.last_poll = time.monotonic()
                return current.snapshot()
            cached = CaptionReader(identifier, port)
            cached.restore()
            return cached.snapshot()
        if (command in ('start','full') and current and current.running and not current.stop.is_set()
                and (command == 'start' or first_missing(current.ranges(), current.duration) >= current.start)):
            current.last_poll = time.monotonic()
            return current.snapshot()
        pending = CaptionReader(identifier, port, mode=mode)
        if reader and reader.running:
            reader.save()
            reader.stop.set()
        pending.restore()
        pending.keep_complete_cache = pending.complete
        if command in ('start', 'full'):
            if pending.complete:
                return pending.snapshot()
            pending.position = first_missing(pending.coverage, pending.duration)
        elif command == 'file':
            if not local_file:
                raise ValueError('Choose a local video or audio file.')
            pending.local_file = local_file
            pending.position = 0
            pending.complete = False
            pending.coverage = []
        else:
            pending.position = position
            pending.complete = False
            pending.coverage = []
        pending.start = max(0, pending.position - .25)
        # Explicit source changes start a new pass. A stopped pass must
        # never overwrite an already complete cached transcript.
        if command in ('start', 'full') or pending.start > 0:
            pending.saved = pending.cues
        pending.cues = []
        pending.running = True
        reader = pending
        threading.Thread(target=reader.run, daemon=True).start()
        return reader.snapshot()
