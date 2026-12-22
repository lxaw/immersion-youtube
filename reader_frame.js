// Runs only inside the isolated local reader's YouTube embed. The caller
// disposes of the entire browser context when reading stops.
({audio, picture, start, speed}) => {
  const video = document.querySelector('video');
  if (!video || !(video.duration > 0) || !isFinite(video.duration) ||
      document.querySelector('.ad-showing,.ad-interrupting')) return null;
  if (video.ended) return {ended:true, time:video.currentTime, duration:video.duration};
  if (video.readyState < 2 || video.seeking || video.currentTime <= 0) return null;
  let reader = window.__immersionReader;
  if (!reader || reader.video !== video) {
    reader = window.__immersionReader = {video, samples:[], audioStart:video.currentTime};
    if (start > 2 && start < video.duration && Math.abs(video.currentTime - start) > 2) {
      video.currentTime = start;
      return null;
    }
  }
  if (video.paused) video.play().catch(() => {});
  if (video.playbackRate !== speed) video.playbackRate = speed;
  const time = video.currentTime;
  const result = {time, duration:video.duration, title:document.title};
  if (picture) {
    try {
      const canvas = reader.canvas ||= document.createElement('canvas');
      const width = video.videoWidth, height = video.videoHeight, crop = Math.round(height * 0.28);
      canvas.width = Math.min(width, 1280);
      canvas.height = Math.round(crop * canvas.width / width);
      canvas.getContext('2d').drawImage(video, 0, height - crop, width, crop, 0, 0, canvas.width, canvas.height);
      result.image = canvas.toDataURL('image/jpeg', .92).split(',')[1];
    } catch {
      result.pictureError = true;
    }
  }
  if (audio && !reader.audio) {
    try {
      // The browser itself is muted. Route this one video to a silent output.
      const ctx = new AudioContext({sampleRate:16000});
      const source = ctx.createMediaElementSource(video);
      const processor = ctx.createScriptProcessor(2048, 1, 1);
      const gain = ctx.createGain();
      gain.gain.value = 0;
      source.connect(processor).connect(gain).connect(ctx.destination);
      video.muted = false;
      reader.audio = {ctx, source, processor, gain};
      reader.audioStart = time;
      processor.onaudioprocess = event => {
        if (video.paused || video.seeking || video.readyState < 3 || reader.samples.length > 160000) return;
        const input = event.inputBuffer.getChannelData(0);
        for (let i=0; i<input.length; i++) {
          reader.samples.push(Math.max(-32768, Math.min(32767, Math.round(input[i] * 32768))));
        }
      };
    } catch { reader.audio = false; result.audioError = true; }
  }
  if (audio && reader.audio && (time - reader.audioStart >= 4.5 || video.duration - time < .75)) {
    const bytes = new Uint8Array(new Int16Array(reader.samples).buffer);
    let binary = '';
    for (let offset=0; offset<bytes.length; offset+=8192) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset+8192));
    }
    result.audio = btoa(binary);
    result.audioStart = reader.audioStart;
    reader.audioStart = time;
    reader.samples = [];
  }
  return result;
}
