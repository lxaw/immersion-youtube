"""Scan a complete local recording at decoding speed, with no media output files."""
import math
import os
import re
import select
import subprocess
import threading
from contextlib import ExitStack, contextmanager
from itertools import zip_longest
from pathlib import Path

import imageio_ffmpeg
import local_asr
import local_ocr


# Deliberately exclude network protocols, playlist/concat demuxers and image sequences.
_FORMATS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,flv,ogg,wav,aiff,aac,mp3,flac'
_FRAME_BYTES = 16000  # Half a second of 16 kHz mono signed 16-bit PCM
_FRAME_SECONDS = 0.5
_VIDEO = ['-map', '0:V:0', '-an', '-vf',
          "fps=2:start_time=0:round=up,crop=iw:trunc(ih*0.28/2)*2:0:ih-oh,"
          "scale=w='min(iw,1280)':h='min(ih,640)':force_original_aspect_ratio=decrease:force_divisible_by=2",
          '-c:v', 'mjpeg', '-q:v', '3', '-threads', '1', '-f', 'image2pipe']
_AUDIO = ['-map', '0:a:0', '-vn', '-ac', '1', '-af', 'aresample=16000:async=1:first_pts=0',
          '-ar', '16000', '-c:a', 'pcm_s16le', '-f', 's16le']


def _input(path, start):
    return [imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-nostdin', '-nostats',
            '-xerror', '-protocol_whitelist', 'file', '-format_whitelist', _FORMATS,
            '-ss', str(start), '-i', os.fspath(path)]


def _probe(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('Choose a nonempty local video or audio file.')
    try:
        result = subprocess.run(_input(path, 0) + ['-t', '0', '-f', 'null', '-'],
                                stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, timeout=15)
    except subprocess.TimeoutExpired as error:
        raise ValueError('The local file could not be opened in time.') from error
    info = result.stderr.decode(errors='replace').split('Stream mapping:')[0]
    duration = re.search(r'^\s*Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', info, re.M)
    if result.returncode or not duration:
        raise ValueError('Choose a readable local recording with a known duration.')
    hours, minutes, seconds = map(float, duration.groups())
    streams = [line for line in info.splitlines() if line.lstrip().startswith('Stream #0:')]
    video = any('Video:' in line and '(attached pic)' not in line for line in streams)
    audio = any('Audio:' in line for line in streams)
    return hours * 3600 + minutes * 60 + seconds, video, audio


class _Stopped(Exception):
    pass


@contextmanager
def _decoder(path, start, output, stop):
    """Read one bounded stream. A cancellation also closes a blocked pipe."""
    process = subprocess.Popen(_input(path, start) + output + ['pipe:1'], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, bufsize=0)
    def packets():
        pending = bytearray()
        while True:
            if stop.is_set():
                raise _Stopped
            if not select.select([process.stdout], [], [], 20)[0]:
                raise ValueError('The local media decoder stopped responding.')
            block = os.read(process.stdout.fileno(), 65536)
            if not block:
                break
            pending.extend(block)
            if output is _VIDEO:
                # FFmpeg encodes each crop as a standalone JPEG. Entropy-coded
                # data escapes FF, so FF D9 always delimits a complete frame.
                while True:
                    end = pending.find(b'\xff\xd9')
                    if end < 0:
                        break
                    yield bytes(pending[:end + 2])
                    del pending[:end + 2]
                if len(pending) > 2_000_000:
                    raise ValueError('The decoded subtitle region is too large.')
            else:
                while len(pending) >= _FRAME_BYTES:
                    yield bytes(pending[:_FRAME_BYTES])
                    del pending[:_FRAME_BYTES]
        if process.wait(timeout=5) or (output is _VIDEO and pending):
            raise ValueError('This recording is incomplete or contains undecodable media.')
        if pending:
            yield bytes(pending)
    try:
        yield packets()
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def scan_file(path: Path, mode: str, start: float, stop: threading.Event, progress) -> float:
    """Deliver ordered progress(position, duration, text, start, end, source) events.

    On cancellation the caller must check stop before marking the file complete.
    The last event is held until both decoders exit successfully.
    """
    if mode not in ('auto', 'picture', 'speech') or not math.isfinite(start) or start < 0:
        raise ValueError('Choose a valid mode and playback position.')
    try:
        path = Path(path).resolve(strict=True)
        duration, video, audio = _probe(path)
    except (OSError, RuntimeError) as error:
        raise ValueError('Could not open this local media file.') from error
    if start >= duration:
        raise ValueError('The requested start lies outside the recording.')
    video = video and mode != 'speech' and local_ocr.available()
    audio = audio and mode != 'picture' and local_asr.available()
    if not (video or audio):
        raise ValueError('No usable stream is available for this recognition mode.')
    if stop.is_set():
        return duration
    # Delay speech decoding until we know a contiguous gap contains no printed
    # subtitles. This keeps speech and picture cues in chronological order.
    gap = bytearray()
    gap_start = start
    sent_to = start
    pending = None

    def emit(text, left, right, source):
        nonlocal pending
        if stop.is_set():
            raise _Stopped
        if pending:
            progress(*pending)
            if stop.is_set():
                raise _Stopped
        pending = (right, duration, text if any(ch.isalnum() for ch in text) else '', left, right, source)

    def flush_gap(right):
        nonlocal gap_start
        if right > gap_start:
            text = local_asr.transcribe(bytes(gap)) if gap else ''
            emit(text, gap_start, right, 'speech' if audio else 'picture')
        gap.clear()
        gap_start = right

    try:
        with ExitStack() as stack:
            images = stack.enter_context(_decoder(path, start, _VIDEO, stop)) if video else ()
            samples = stack.enter_context(_decoder(path, start, _AUDIO, stop)) if audio else ()
            for index, (image, pcm) in enumerate(zip_longest(images, samples)):
                if stop.is_set():
                    raise _Stopped
                left = start + index * _FRAME_SECONDS
                if left >= duration:
                    if left > duration + 1:
                        raise ValueError('The file duration does not match its media streams.')
                    continue
                right = min(duration, left + (_FRAME_SECONDS if image else len(pcm) / 32000))
                text = local_ocr.read_frame(image) if image else ''
                if text:
                    flush_gap(left)
                    emit(text, left, right, 'picture')
                    gap_start = right
                else:
                    if pcm:
                        gap.extend(pcm)
                    if right - gap_start >= 5 or not pcm:
                        flush_gap(right)
                sent_to = right
            if sent_to <= start or duration - sent_to > 0.15:
                raise ValueError('The recording ended before its stated duration.')
            flush_gap(duration)
            if pending and not stop.is_set():
                progress(duration, duration, pending[2], pending[3], duration, pending[5])
    except _Stopped:
        pass
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('The local recording could not be fully decoded.') from error
    return duration
