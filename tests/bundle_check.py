"""Offline backend smoke test.

Run .venv/bin/python tests/bundle_check.py /path/to/immersion-server.
Without an argument, test this checkout's server.py with the current interpreter.
"""
import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import wave


ROOT = Path(__file__).resolve().parents[1]
VIDEO_ID = 'LocalClip01'
VOICE = ROOT / 'data/asr/zh.wav'
DURATION = 62


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def fixtures(work):
    # Only fixture creation uses the development FFmpeg. The backend has
    # no explicit executable override and must locate its own decoder.
    from imageio_ffmpeg import get_ffmpeg_exe

    ffmpeg = [get_ffmpeg_exe(), '-nostdin', '-hide_banner', '-loglevel', 'error']
    with wave.open(str(VOICE), 'rb') as sample:
        require((sample.getframerate(), sample.getnchannels(), sample.getsampwidth()) == (16000, 1, 2),
                'The test recording must contain 16 kHz mono PCM16.')
        pcm = sample.readframes(sample.getnframes())
    video = work / '中文 sample.mp4'
    # Put the printed subtitle beyond the former one-minute failure point.
    draw = ("drawtext=fontfile=/System/Library/Fonts/STHeiti Medium.ttc:text=我們一起去散步:"
            "fontsize=32:fontcolor=white:x=(w-tw)/2:y=h-58:enable='gte(t,60)'")
    subprocess.run(ffmpeg + ['-f', 'lavfi', '-i', 'color=c=black:s=768x432:r=8',
                             '-i', str(VOICE), '-vf', draw, '-af', 'apad', '-t', str(DURATION),
                             '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac', str(video)],
                   check=True, timeout=20)
    jpeg = subprocess.check_output(ffmpeg + ['-ss', '61', '-i', str(video), '-vf', 'crop=iw:120:0:ih-oh',
                                             '-frames:v', '1', '-c:v', 'mjpeg', '-q:v', '2',
                                             '-f', 'image2pipe', 'pipe:1'], timeout=15)
    return pcm, jpeg, video


def request(port, path, body=None, mime='application/json', session=None, expected=200):
    headers = {'Origin': f'http://127.0.0.1:{port}'}
    if session:
        headers['X-Immersion-Session'] = session
    if body is not None:
        headers['Content-Type'] = mime
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=25)
    try:
        connection.request('GET' if body is None else 'POST', path, body, headers)
        response = connection.getresponse()
        payload = response.read()
        require(response.status == expected, f'{path} returned {response.status} {payload[:300]!r}')
        return json.loads(payload) if path.startswith('/api/') else payload
    finally:
        connection.close()


def check(port, session, process, work, sample):
    pcm, jpeg, video = sample
    deadline = time.monotonic() + 30
    while True:
        require(process.poll() is None, 'Backend exited during startup.')
        try:
            health = request(port, '/api/health')
            break
        except ConnectionRefusedError:
            if time.monotonic() > deadline:
                raise TimeoutError('Backend did not open a local listener.')
            time.sleep(.1)
    require(health['pid'] == process.pid and health['captionReader'], 'Wrong process or backend version.')
    require(health['dictionaryEntries'] > 100000, 'CC-CEDICT data is missing.')
    require(b'id="video-form"' in request(port, '/?desktop=1'), 'Missing desktop workspace.')
    for asset in ('app.js', 'style.css', 'captions.js', 'captions.css', 'study.css', 'retro.css'):
        require(request(port, '/' + asset).strip(), f'Missing asset {asset}.')
    entry = request(port, '/api/dictionary?word=' + urllib.parse.quote('古典樂'))
    require(any('classical music' in gloss for item in entry['entries'] for gloss in item['definitions']),
            'Missing Traditional Chinese definition for 古典樂.')
    text = '古典樂在電影裡有一種奇異的力量。'
    words = request(port, '/api/tokenize', {'texts': [text]})['tokens'][0]
    require(''.join(word['text'] for word in words) == text, 'Tokenization changed the original text.')
    require(words[0]['text'] == '古典樂' and words[0]['pinyin'] == 'gǔ diǎn yuè', 'Wrong word or reading.')
    print('PASS desktop assets, CC-CEDICT, segmentation and pinyin', flush=True)

    mandarin = request(port, '/api/translate', {'text': 'I like music.', 'source': 'en', 'target': 'zh'})
    require(mandarin['language'] == 'zh' and '音乐' in mandarin['text'],
            f'Unexpected Mandarin translation {mandarin!r}')
    require(''.join(t['text'] for t in mandarin['tokens']) == mandarin['text'],
            'Tokenization changed the translated subtitle.')
    require(any(t['hanzi'] and t['text'] == '音乐' and t['pinyin'] == 'yīn yuè'
                for t in mandarin['tokens']), 'Missing reading for the translated word 音乐.')
    english = request(port, '/api/translate', {'text': '我喜歡音樂。', 'source': 'zh', 'target': 'en'})
    require(english['language'] == 'en' and 'music' in english['text'].lower(),
            f'Unexpected English translation {english!r}')
    print('PASS offline English ↔ Mandarin translation and translated pinyin', flush=True)

    speech = request(port, '/api/asr', pcm, 'audio/pcm')['text']
    require('早上' in speech and '下午' in speech, f'Unexpected Mandarin recognition {speech!r}')
    picture = request(port, '/api/ocr', jpeg, 'image/jpeg')['text']
    require('散步' in picture, f'Unexpected text from Vision {picture!r}')
    print('PASS SenseVoice and Apple Vision', flush=True)

    source = {'path': str(video), 'video': VIDEO_ID, 'mode': 'auto'}
    request(port, '/api/local-media', source, expected=403)
    job = request(port, '/api/local-media', source, session=session)
    deadline = time.monotonic() + 50
    while job['running']:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Local scan stalled at {job['position']} seconds.")
        time.sleep(.2)
        job = request(port, '/api/reader', {'video': VIDEO_ID, 'action': 'status', 'job': job['job']})
    require(not job['error'] and job['complete'], f'Local scan failed {job!r}')
    require(job['duration'] == DURATION and job['position'] == DURATION and
            job['coverage'] == [[0, DURATION]], 'Local scan missed part of the recording.')
    require(any(row['source'] == 'speech' and '早上' in row['text'] for row in job['cues']),
            'Full-file speech recognition missed the opening.')
    require(any(row['source'] == 'picture' and row['start'] >= 60 and '散步' in row['text']
                for row in job['cues']), 'The subtitle after one minute was not recovered.')
    saved = json.loads((work / 'state/captions' / (VIDEO_ID + '.json')).read_text())
    require(saved['complete'] and saved['cues'] == job['cues'], 'Results were not persisted to isolated storage.')
    print('PASS session check, local FFmpeg decoding, 62-second coverage and isolated cache', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backend', type=Path, nargs='?', default=ROOT / 'server.py')
    backend = parser.parse_args().backend.absolute()
    command = [str(backend)] if backend.suffix != '.py' else [sys.executable, '-B', str(backend)]
    with tempfile.TemporaryDirectory(prefix='immersion-bundle-') as directory:
        work = Path(directory)
        sample = fixtures(work)
        session = secrets.token_hex(24)
        env = dict(os.environ)
        for key in ('PYTHONPATH', 'PYTHONHOME', 'IMAGEIO_FFMPEG_EXE', 'FFMPEG_BINARY', 'VIRTUAL_ENV'):
            env.pop(key, None)
        env.update(IMMERSION_SESSION=session, IMMERSION_DATA_DIR=str(work / 'state'),
                   TMPDIR=directory, PYTHONDONTWRITEBYTECODE='1')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        with tempfile.TemporaryFile(dir=directory) as log:
            process = subprocess.Popen(command + ['--port', str(port), '--parent', str(os.getpid())],
                                       cwd=work, env=env, stdout=log, stderr=log)
            try:
                check(port, session, process, work, sample)
            except BaseException:
                log.seek(0)
                print(log.read().decode(errors='replace')[-3000:], file=sys.stderr)
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    main()
