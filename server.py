#!/usr/bin/env python3
"""Local YouTube immersion companion. Run: python3 server.py."""
import argparse
import html
import json
import os
import signal
import ssl
import sys
import re
import threading
import time
import bisect
import urllib.parse
import urllib.request
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import caption_reader
import local_ocr
import local_asr
import local_translation
from transcript_text import parse_transcript_text

ROOT = Path(__file__).resolve().parent
DICTIONARY = {}
DICT_LOCK = threading.Lock()
VIDEO_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
blocked_until = 0


def video_id(value):
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        return value
    parsed = urllib.parse.urlparse(value)
    host = (parsed.hostname or '').lower()
    if parsed.scheme not in ('http', 'https'):
        raise ValueError('Paste a YouTube video URL or its 11-character video ID.')
    if host in ('youtu.be', 'www.youtu.be'):
        candidate = parsed.path.strip('/').split('/')[0]
    elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'www.youtube-nocookie.com'):
        parts = parsed.path.strip('/').split('/')
        candidate = parts[1] if len(parts) > 1 and parts[0] in ('embed', 'shorts', 'live') else urllib.parse.parse_qs(parsed.query).get('v', [''])[0]
    else:
        candidate = ''
    if not VIDEO_ID.fullmatch(candidate):
        raise ValueError('That link does not contain a valid YouTube video ID.')
    return candidate


def load_dictionary():
    with DICT_LOCK:
        if DICTIONARY:
            return
        path = ROOT / 'data' / 'cedict_ts.u8'
        if not path.exists():
            return
        with path.open(encoding='utf-8') as source:
            for line in source:
                match = re.match(r'^(\S+) (\S+) \[(.+?)\] /(.+)/$', line.strip())
                if match:
                    traditional, simplified, pronunciation, meanings = match.groups()
                    entry = dict(word=simplified, traditional=traditional, pinyin=pronunciation, definitions=meanings.split('/'))
                    for key in {traditional, simplified}:
                        DICTIONARY.setdefault(key, []).append(entry)


def lookup(word):
    load_dictionary()
    entries = DICTIONARY.get(word, [])
    reading = ' '.join(t['pinyin'] for t in tokenize(word) if t['hanzi']) if entries else ''
    return {'word': word, 'pinyin': reading, 'entries': entries[:12], 'dictionaryReady': bool(DICTIONARY)}


def segment_hanzi(text):
    """Keep natural word breaks, repairing unknown groups using both CEDICT scripts."""
    import jieba
    natural = set()
    offset = 0
    for word in jieba.cut(text):
        natural.add((offset, offset + len(word)))
        offset += len(word)
    costs = [0] * (len(text) + 1)
    ends = [0] * len(text)
    for start in range(len(text) - 1, -1, -1):
        choices = []
        for end in range(start + 1, min(start + 9, len(text)) + 1):
            word = text[start:end]
            if end > start + 1 and word not in DICTIONARY:
                continue
            penalty = 1 if (start, end) in natural else 1.35
            choices.append((penalty + costs[end], end))
        costs[start], ends[start] = min(choices)
    offset = 0
    while offset < len(text):
        yield text[offset:ends[offset]]
        offset = ends[offset]


COMMON_READINGS = {'得':'de', '的':'de', '了':'le', '着':'zhe', '著':'zhe', '么':'me',
                   '嗎':'ma', '吗':'ma', '個':'gè', '个':'gè'}


@lru_cache(maxsize=1)
def tls_context():
    """Use the bundled certificates. Python's default path only exists on the build Mac."""
    import certifi
    return ssl.create_default_context(cafile=certifi.where())


@lru_cache(maxsize=16384)
def word_reading(word):
    """Resolve polyphonic characters in their word before assigning tones."""
    from pypinyin import Style, lazy_pinyin
    from pypinyin.contrib.tone_convert import to_tone
    readings = {entry['pinyin'].lower() for entry in DICTIONARY.get(word, [])}
    if len(readings) == 1 and len(word) > 1:
        syllables = readings.pop().split()
        if len(syllables) == len(word):
            return [to_tone(s.replace('u:', 'v')) for s in syllables]
    # Common particles have other dictionary readings as standalone characters.
    if word in COMMON_READINGS:
        return [COMMON_READINGS[word]]
    syllables = lazy_pinyin(word, style=Style.TONE, errors=lambda s: [''] * len(s))
    if len(syllables) != len(word):
        return [word_reading(ch)[0] if len(word)>1 else '' for ch in word]
    return syllables


def tokenize(text):
    load_dictionary()
    tokens = []
    for run in re.findall(r'[\u3400-\u9fff]+|[^\u3400-\u9fff]+', text):
        if not '\u3400' <= run[0] <= '\u9fff':
            tokens.append({'text':run, 'pinyin':'', 'hanzi':False})
            continue
        for word in segment_hanzi(run):
            syllables = word_reading(word)
            tokens.append({'text':word, 'pinyin':' '.join(syllables), 'hanzi':True})
    return tokens


def choose_tracks(tracks, language):
    """Prefer manual tracks across Chinese locales, with an exact ASR override."""
    kind, _, requested = language.rpartition(':')
    if kind and kind not in ('manual', 'asr'):
        raise ValueError('Unknown caption source.')
    family = {'zh':('zh','cmn'), 'en':('en',), 'ja':('ja',)}.get(requested)
    def matches(track):
        code = track.language_code
        if kind and track.is_generated != (kind == 'asr'):
            return False
        if family and (not kind or language == 'asr:zh'):
            return code.lower().split('-')[0] in family
        return code == requested
    return sorted(filter(matches, tracks), key=lambda track: (track.is_generated, track.language_code != requested))


def read_track(tracks, language):
    available = [{'code':t.language_code, 'name':t.language, 'generated':t.is_generated,
                  'selector':('asr:' if t.is_generated else 'manual:') + t.language_code} for t in tracks]
    last_error = None
    for selected in choose_tracks(tracks, language):
        try:
            raw = selected.fetch()
            cues = [{'start':s.start, 'end':s.start + s.duration, 'text':html.unescape(s.text).replace('\n', ' ')}
                    for s in raw if s.text.strip() and s.duration > 0]
            if cues:
                break
        except Exception as error:
            if type(error).__name__ in ('IpBlocked', 'RequestBlocked'):
                raise
            last_error = error
    else:
        if last_error:
            raise last_error
        return {'cues': [], 'tracks':available, 'message':'No matching YouTube caption track was available.'}
    return finish_track(selected, cues, available)


def transcript(identifier, language):
    import requests
    from youtube_transcript_api import YouTubeTranscriptApi
    class TimeoutSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault('timeout', 8)
            return super().request(*args, **kwargs)
    api = YouTubeTranscriptApi(http_client=TimeoutSession())
    return read_track(list(api.list(identifier)), language)


def finish_track(selected, cues, available):
    translated = []
    english = selected.language_code.startswith('en')
    if selected.is_translatable:
        try:
            # The library validates translation availability. Its language
            # objects are dataclasses in current releases.
            target = 'en'
            if english:
                codes = {item.language_code for item in selected.translation_languages}
                target = next(code for code in ('zh-Hans', 'zh-Hant', 'zh', 'zh-CN', 'zh-TW') if code in codes)
            translated = [{'start': s.start, 'text': html.unescape(s.text).replace('\n', ' ')} for s in selected.translate(target).fetch()]
        except Exception:
            pass
    times = [row['start'] for row in translated]
    for cue in cues:
        cue['translation'] = ''
        if translated:
            index = bisect.bisect_left(times, cue['start'])
            nearest = min(translated[max(index-1, 0):index+1], key=lambda t: abs(t['start'] - cue['start']))
            if abs(nearest['start'] - cue['start']) < 2:
                cue['translation'] = nearest['text']
                cue['translationLanguage'] = 'zh' if english else 'en'
    return {'cues':cues, 'tracks':available, 'language':selected.language_code, 'generated':selected.is_generated,
            'selector':('asr:' if selected.is_generated else 'manual:') + selected.language_code}


def parse_subtitles(content):
    content = content.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    timestamp = r'(?:(\d{1,3}):)?(\d{2}):(\d{2})[.,](\d{3})'
    timing = re.compile(timestamp + r'\s*-->\s*' + timestamp)
    def seconds(parts):
        hours, minutes, secs, millis = parts
        return int(hours or 0) * 3600 + int(minutes) * 60 + int(secs) + int(millis) / 1000
    cues = []
    for block in re.split(r'\n\s*\n', content):
        lines = block.splitlines()
        for index, line in enumerate(lines):
            match = timing.search(line)
            if match:
                start, end = seconds(match.groups()[:4]), seconds(match.groups()[4:])
                text = html.unescape(re.sub(r'<[^>]*>', '', ' '.join(lines[index + 1:]))).strip()
                if text and end > start:
                    cues.append({'start': start, 'end': end, 'text': text, 'translation': ''})
                break
    return sorted(cues, key=lambda cue: cue['start'])


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / 'static'), **kwargs)

    def json_response(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        global blocked_until
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        value = lambda key, default='': params.get(key, [default])[0]
        try:
            if parsed.path == '/api/health':
                load_dictionary()
                return self.json_response({'ok': True, 'pid':os.getpid(), 'dictionaryEntries': len(DICTIONARY), 'captionReader': True})
            if parsed.path == '/api/dictionary':
                return self.json_response(lookup(value('word')[:100]))
            if parsed.path == '/api/transcript':
                identifier = video_id(value('video'))
                if time.monotonic() < blocked_until:
                    return self.json_response({'error': 'YouTube is rate-limiting direct caption requests.', 'reason': 'blocked'}, 429)
                try:
                    result = transcript(identifier, value('lang', 'zh'))
                except ImportError:
                    return self.json_response({'error': 'Caption support is not installed. Run ./start.command to install dependencies, or import an SRT/VTT file.'}, 503)
                except Exception as error:
                    name = type(error).__name__
                    messages = {'RequestBlocked': 'YouTube blocked caption requests from this connection.', 'IpBlocked': 'YouTube blocked caption requests from this connection.', 'TranscriptsDisabled': 'Captions are disabled for this video.', 'VideoUnavailable': 'This video is unavailable.', 'AgeRestricted': 'This video requires age verification.'}
                    if name in ('IpBlocked', 'RequestBlocked'):
                        blocked_until = time.monotonic() + 600
                        return self.json_response({'error': messages[name], 'reason': 'blocked'}, 429)
                    return self.json_response({'error': messages.get(name, 'Could not retrieve captions from YouTube.'), 'reason': name}, 502)
                return self.json_response(result)
            if parsed.path == '/api/metadata':
                identifier = video_id(value('video'))
                url = 'https://www.youtube.com/oembed?' + urllib.parse.urlencode({'url': 'https://www.youtube.com/watch?v=' + identifier, 'format': 'json'})
                try:
                    with urllib.request.urlopen(url, timeout=12, context=tls_context()) as response:
                        metadata = json.load(response)
                    return self.json_response({key: metadata.get(key, '') for key in ('title', 'author_name', 'thumbnail_url')})
                except Exception:
                    return self.json_response({'title': 'YouTube video', 'author_name': '', 'thumbnail_url': ''})
            if parsed.path.startswith('/api/'):
                return self.json_response({'error': 'Unknown endpoint.'}, 404)
        except ValueError as error:
            return self.json_response({'error': str(error)}, 400)
        super().do_GET()

    def do_POST(self):
        try:
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host', ''):
                return self.json_response({'error': 'Cross-origin requests are not allowed.'}, 403)
            size = int(self.headers.get('Content-Length', '0'))
            if size < 0 or size > 2_000_000:
                return self.json_response({'error': 'Subtitle file exceeds the 2 MB limit.'}, 413)
            if self.path in ('/api/ocr', '/api/asr'):
                image = self.path == '/api/ocr'
                if (origin != 'http://' + self.headers.get('Host', '') or
                    self.headers.get('Host') not in ('127.0.0.1:%s' % self.server.server_port, 'localhost:%s' % self.server.server_port) or
                    self.headers.get_content_type() != ('image/jpeg' if image else 'audio/pcm')):
                    return self.json_response({'error': 'Use the tab reader in Immersion.'}, 403)
                try:
                    raw = self.rfile.read(size)
                    text = local_ocr.read_frame(raw) if image else local_asr.transcribe(raw)
                    return self.json_response({'text':text if any(c.isalnum() for c in text) else ''})
                except RuntimeError as error:
                    return self.json_response({'error': str(error)}, 503)
            data = json.loads(self.rfile.read(size))
            if self.path == '/api/translate':
                if (self.headers.get_content_type() != 'application/json' or
                        self.headers.get('Host') not in ('127.0.0.1:%s' % self.server.server_port, 'localhost:%s' % self.server.server_port)):
                    return self.json_response({'error':'Use the local player to translate a subtitle.'}, 403)
                target = data.get('target')
                try:
                    translated = local_translation.translate(data.get('text'), data.get('source'), target)
                except (ImportError, OSError, RuntimeError):
                    return self.json_response({'error':'Offline translation is unavailable. Check the installed models.'}, 503)
                result = {'text':translated, 'language':target}
                if target == 'zh':
                    result['tokens'] = tokenize(translated)
                return self.json_response(result)
            if self.path == '/api/local-media':
                session = os.getenv('IMMERSION_SESSION')
                if (not session or self.headers.get('X-Immersion-Session') != session or
                        origin != 'http://127.0.0.1:%s' % self.server.server_port):
                    return self.json_response({'error':'Choose a file from the desktop app.'}, 403)
                media = Path(data.get('path',''))
                if not media.is_absolute() or not media.is_file():
                    raise ValueError('Select a readable video or audio file.')
                return self.json_response(caption_reader.control(video_id(data.get('video','')),
                    self.server.server_port, 'file', data.get('mode','auto'), local_file=media))
            if self.path == '/api/reader':
                if (self.headers.get_content_type() != 'application/json' or
                    self.headers.get('Host') not in ('127.0.0.1:%s' % self.server.server_port, 'localhost:%s' % self.server.server_port)):
                    return self.json_response({'error': 'Only the local app can open the reader.'}, 403)
                return self.json_response(caption_reader.control(
                    video_id(data.get('video', '')), self.server.server_port, data.get('action'),
                    data.get('mode', 'auto'), position=float(data.get('position', 0)), job=data.get('job')))
            if self.path == '/api/tokenize':
                texts = data.get('texts', [])
                if not isinstance(texts, list) or len(texts) > 100 or any(not isinstance(t, str) or len(t) > 5000 for t in texts):
                    raise ValueError('Submit up to 100 subtitle lines at a time.')
                return self.json_response({'tokens': [tokenize(t) for t in texts]})
            if self.path == '/api/subtitles':
                content = data.get('content', '')
                if not isinstance(content, str):
                    raise ValueError('Subtitle content must be text.')
                cues = parse_subtitles(content)
                if not cues and '-->' not in content:
                    cues = parse_transcript_text(content)
                return self.json_response({'cues': cues})
            return self.json_response({'error': 'Unknown endpoint.'}, 404)
        except ImportError:
            return self.json_response({'error': 'Word segmentation needs jieba and pypinyin. Run ./start.command.'}, 503)
        except (ValueError, TypeError, AttributeError) as error:
            return self.json_response({'error': str(error)}, 400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--parent', type=int, help='Exit if the desktop app exits.')
    args = parser.parse_args()
    threading.Thread(target=load_dictionary, daemon=True).start()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    if args.parent:
        def monitor():
            while os.getppid() == args.parent:
                time.sleep(1)
            server.shutdown()
        threading.Thread(target=monitor, daemon=True).start()
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print('Immersion is ready at http://127.0.0.1:%s' % args.port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if caption_reader.reader:
            caption_reader.reader.stop.set()
            caption_reader.reader.save()
        server.server_close()


if __name__ == '__main__':
    main()
