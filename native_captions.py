"""Read timed Chinese text or samples from the app's isolated WebKit helper."""
import base64
import json
import os
from pathlib import Path
import select
import subprocess
import time

import local_asr
import local_ocr

HELPER = Path(__file__).resolve().parent / 'data' / 'ocr' / 'immersion-reader'


def scan(job, append):
    """Read continuously from the earliest missing point. Never certify a seek as coverage."""
    begin = job.start
    stalled = 0
    for attempt in range(10):
        if job.stop.is_set():
            return
        initial = job.position
        finished = _play(job, append, begin)
        if finished or job.stop.is_set():
            return
        stalled = stalled + 1 if job.position - initial < 1 else 0
        if stalled >= 3:
            break
        begin = max(begin, job.position - .4)
        job.phase = 'Resuming'
        job.stop.wait(min(2 ** stalled, 4))
    if not job.duration:
        raise ValueError('YouTube did not start playing this video. Try again or choose a local copy of it.')
    raise ValueError('Playback stopped before the end. Resume or choose a local copy of this video.')


def _play(job, append, begin):
    job.phase = 'Opening video'
    cmd = [str(HELPER), job.identifier, str(job.port), str(begin), job.mode, str(os.getpid())]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    last_save = last_position = begin
    last_text = job.cues[-1]['end'] if job.cues else -100
    received = time.monotonic()
    pending = bytearray()
    try:
        while not job.stop.is_set():
            if time.monotonic() - received > 36:
                return False
            if b'\n' not in pending:
                if not select.select([proc.stdout], [], [], .35)[0]:
                    continue
                chunk = proc.stdout.read(262144)
                if not chunk:
                    return False
                pending.extend(chunk)
                if len(pending)>2500000:
                    raise ValueError('The player returned an invalid sample.')
                continue
            line, _, pending = pending.partition(b'\n')
            msg = json.loads(line)
            if msg.get('error'):
                return False
            received = time.monotonic()
            if msg.get('title'):
                job.title=msg['title'].removesuffix(' - YouTube')
            if 'track' in msg:
                if job.accept_track(msg['track'], msg.get('generated'), float(msg['duration'])):
                    return True
                continue
            t, duration = float(msg['time']), float(msg['duration'])
            if not 0 < duration < 604800 or not 0 <= t <= duration + .25:
                continue
            if t > last_position + 2.1 or t < last_position - 1:
                return False
            if job.duration and abs(job.duration-duration)>3:
                raise ValueError('The video duration changed. Start a new scan from the beginning.')
            job.duration=duration
            job.phase='Reading picture' if job.mode == 'picture' or msg.get('audioError') else 'Reading video'
            text=msg.get('text') or ''
            source='youtube' if text else 'picture'
            if not text and msg.get('image'):
                text=local_ocr.read_frame(base64.b64decode(msg['image']))
            if not text and msg.get('pictureError') and (job.mode=='picture' or msg.get('audioError')):
                raise ValueError('The player did not expose the video frames. Choose a local video file.')
            if job.mode=='speech' and msg.get('audioError'):
                raise ValueError('No audio from this player. Choose a matching video or audio file in Subtitle options.')
            if text:
                with job.lock:
                    append(job.cues,text,max(0,t-.22),min(t+.52,duration),source)
                    last_text=t
                    job.source=source
            if msg.get('audio') and last_text < msg['audioStart']-.45 and local_asr.available():
                spoken=local_asr.transcribe(base64.b64decode(msg['audio']))
                if any(c.isalnum() for c in spoken):
                    with job.lock:
                        append(job.cues,spoken,msg['audioStart'],t,'speech')
                        job.source='speech'
            last_position=job.position=t
            if t-last_save>=8:
                job.save()
                last_save=t
            if msg.get('ended'):
                if not job.cues and begin < 1:
                    raise ValueError('No readable Mandarin subtitles found. Choose a matching video or audio file in Subtitle options.')
                spans=job.ranges()
                job.complete=bool(len(spans)==1 and spans[0][0]<.8 and spans[0][1]>=duration-.5)
                return True
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    return False
