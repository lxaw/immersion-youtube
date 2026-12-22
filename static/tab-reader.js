'use strict';

// The same file is also loaded in the audio worklet. The AudioContext resamples
// to 16 kHz and the worklet mixes down to mono without echoing into the tab.
if (typeof AudioWorkletProcessor !== 'undefined') {
  registerProcessor('immersion-pcm', class extends AudioWorkletProcessor {
    constructor() {
      super();
      this.block = new Int16Array(3200);
      this.used = 0;
    }
    process([channels]) {
      if (!channels.length) return true;
      for (let i = 0; i < channels[0].length; i++) {
        let value = 0;
        for (const channel of channels) value += channel[i];
        value = Math.max(-1, Math.min(1, value / channels.length));
        this.block[this.used++] = Math.round(value * 32767);
        if (this.used === this.block.length) {
          this.port.postMessage(this.block, [this.block.buffer]);
          this.block = new Int16Array(3200);
          this.used = 0;
        }
      }
      return true;
    }
  });
}

// Call directly from a click. No video element, pixel read or audio graph is
// created until Chrome confirms the tab's unique capture handle and origin.
async function startTabReader({onCue, onStatus, onStop}) {
  const media = navigator.mediaDevices;
  if (!media?.getDisplayMedia || !media.setCaptureHandleConfig || window !== window.top) {
    throw new Error('Open Immersion in a separate Chrome tab to read this player.');
  }
  const handle = crypto.randomUUID();
  const videoId = state.videoId;
  const player = document.getElementById('player-card');
  const controller = new AbortController();
  const {signal} = controller;
  let stream, track, preview, context, worklet, timer, status;
  let stopped = false, started = false, previous, segment = 0;
  let lastPicture = -Infinity, picture, reading = false;
  let samples = [], sampleStart, speaking = false;
  const verified = () => {
    const identity = track.getCaptureHandle?.();
    return track.readyState === 'live' && track.getSettings().displaySurface === 'browser' &&
      identity?.origin === location.origin && identity.handle === handle;
  };
  function stop(message = 'Tab reading stopped.') {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    controller.abort();
    stream?.getTracks().forEach(t => t.stop());
    if (preview) preview.srcObject = null;
    worklet?.port.close();
    context?.close().catch(() => {});
    media.setCaptureHandleConfig({handle:'', exposeOrigin:false, permittedOrigins:[]});
    if (started) onStop(message);
  }
  function fail(error) {
    if (!stopped) stop(error.message || 'Could not read this tab.');
  }
  function report(message) {
    if (status !== message) onStatus(status = message);
  }
  function active() {
    if (stopped) return false;
    if (document.hidden || videoId !== state.videoId || !verified()) {
      stop('Tab reading stopped. Return to the video and select Read this tab to resume.');
      return false;
    }
    return state.playing && !track.muted && Number.isFinite(state.time);
  }
  async function recognize(path, type, body) {
    const response = await fetch(path, {
      method:'POST', headers:{'Content-Type':type}, body, signal, redirect:'error', mode:'same-origin'
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Local recognition failed.');
    return result.text.trim();
  }
  function sameLine(a, b) {
    const [x, y] = [a, b].map(s => s.replace(/[\p{P}\s]/gu, ''));
    return x === y || (Math.min(x.length, y.length) >= 5 && Math.abs(x.length - y.length) <= 1 &&
      (x.includes(y) || y.includes(x)));
  }
  async function pictureAt(time, generation) {
    const box = player.getBoundingClientRect();
    const top = box.top + box.height * .72;
    if (box.width <= 0 || top < 0 || box.left < 0 || box.bottom > innerHeight || box.right > innerWidth ||
        !player.contains(document.elementFromPoint(box.left + box.width / 2, top + 2))) {
      report('Keep the bottom of the player in view to read subtitles.');
      return;
    }
    if (!preview.videoWidth || !preview.videoHeight) return;
    report(context ? 'Reading on-screen Chinese and Mandarin audio' : 'Reading on-screen Chinese · tab audio off');
    // Chrome can exclude the sharing toolbar from the captured height.
    // Scale both dimensions by width so the crop stays aligned.
    const sx = preview.videoWidth / innerWidth, sy = sx;
    if (box.bottom * sy > preview.videoHeight + 1) {
      report('Keep the full player visible and resize the window to fit.');
      return;
    }
    const captureX = box.left * sx;
    const captureY = top * sy;
    const canvas = document.createElement('canvas');
    canvas.width = Math.min(1440, Math.floor(box.width * sx));
    canvas.height = Math.round(canvas.width * .28 * box.height / box.width);
    canvas.getContext('2d').drawImage(preview, captureX, captureY, box.width * sx,
      box.height * .28 * sy, 0, 0, canvas.width, canvas.height);
    const jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .91));
    if (!jpeg || !active() || segment !== generation) return;
    // During playback the controls can temporarily obscure the printed line.
    const text = await recognize('/api/ocr', 'image/jpeg', jpeg);
    if (/more\s*[vy][iil1]?d[e3]os?|more\s*[vy]deos?|更多影片|更多视频|watch on youtube/i.test(text)) {
      report('Move the pointer off the video so the controls can fade.');
      return;
    }
    if (!text || !active() || segment !== generation) return;
    const repeat = picture && time - lastPicture < 1.6 && sameLine(picture.text, text);
    picture = {
      text:repeat && picture.text.length > text.length ? picture.text : text,
      start:repeat ? picture.start : time, end:time + 1.1, source:'picture', translation:''
    };
    lastPicture = time;
    samples = [];
    onCue({...picture});
  }
  async function readAudio(block) {
    if (!active() || state.time - lastPicture < .7) {
      samples = [];
      return;
    }
    if (!samples.length) sampleStart = Math.max(0, state.time - .2 * (state.rate || 1));
    samples.push(block);
    if (samples.length < 20) return;
    const start = sampleStart, end = state.time, generation = segment;
    const pcm = new Int16Array(block.length * samples.length);
    samples.forEach((part, i) => pcm.set(part, i * block.length));
    samples = [];
    if (speaking || end <= start) return;
    speaking = true;
    try {
      const text = await recognize('/api/asr', 'audio/pcm', pcm.buffer);
      if (text && active() && generation === segment && lastPicture < start) {
        onCue({text, start, end, source:'speech', translation:''});
      }
    } finally {
      speaking = false;
    }
  }
  function tick() {
    try {
      const running = active();
      if (stopped) return;
      if (!running || (previous !== undefined && (state.time < previous - .15 || state.time > previous + 1.5))) {
        segment++;
        samples = [];
        picture = null;
        lastPicture = -Infinity;
      }
      previous = state.time;
      if (!running) {
        report('Press play to read this tab.');
      } else if (!reading) {
        reading = true;
        pictureAt(state.time, segment).catch(fail).finally(() => {reading = false;});
      }
    } catch (error) { fail(error); }
  }
  try {
    media.setCaptureHandleConfig({handle, exposeOrigin:true, permittedOrigins:[location.origin]});
    stream = await media.getDisplayMedia({
      video:true, audio:{suppressLocalAudioPlayback:false}, preferCurrentTab:true,
      selfBrowserSurface:'include', surfaceSwitching:'exclude', systemAudio:'exclude',
      monitorTypeSurfaces:'exclude'
    });
    [track] = stream.getVideoTracks();
    if (!track || !verified() || document.hidden || state.videoId !== videoId) {
      throw new Error('Choose this Immersion tab in Chrome’s share dialog. Other tabs and windows cannot be read.');
    }
    const end = () => stop();
    for (const item of stream.getTracks()) item.addEventListener('ended', end, {signal});
    track.addEventListener('capturehandlechange', end, {signal});
    document.addEventListener('visibilitychange', () => {if (document.hidden) end();}, {signal});
    window.addEventListener('pagehide', end, {signal});
    preview = document.createElement('video');
    preview.muted = true;
    preview.playsInline = true;
    preview.srcObject = stream;
    await preview.play();
    if (!stopped && stream.getAudioTracks().length) {
      context = new AudioContext({sampleRate:16000});
      await context.audioWorklet.addModule('/tab-reader.js');
      worklet = new AudioWorkletNode(context, 'immersion-pcm');
      worklet.port.onmessage = ({data}) => readAudio(data).catch(fail);
      context.createMediaStreamSource(stream).connect(worklet).connect(context.destination);
      await context.resume();
    }
    if (stopped || !verified()) throw new Error('Tab sharing ended before the reader was ready.');
    started = true;
    timer = setInterval(tick, 450);
    tick();
    return stop;
  } catch (error) {
    stop();
    if (error.name === 'NotAllowedError') throw new Error('Tab sharing was cancelled or denied.');
    throw error;
  }
}
