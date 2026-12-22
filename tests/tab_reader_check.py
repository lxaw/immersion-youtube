"""Exercise real canvas cropping and an audio worklet with synthetic tab tracks only."""
import struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright

SCRIPT = Path(__file__).resolve().parents[1] / "static" / "tab-reader.js"
HTML = """
<div id="player-card" style="position:absolute;left:80px;top:50px;width:500px;height:300px"></div>
<script src="/tab-reader.js"></script>
<script>
const state = {time: 3, playing:false, videoId:'abc123'};
const cues=[], status=[], stopped=[], crops=[];
let handle, stream, valid=true, readAudio=true, oscillator;
const originalDraw = CanvasRenderingContext2D.prototype.drawImage;
CanvasRenderingContext2D.prototype.drawImage = function(...args) {
  crops.push(args.slice(1));
  originalDraw.apply(this,args);
};
navigator.mediaDevices.setCaptureHandleConfig = config => {handle = config.handle;};
navigator.mediaDevices.getDisplayMedia = async () => {
  const source = document.createElement('canvas');
  source.width=800;
  source.height=600;
  const ctx = source.getContext('2d');
  stream = source.captureStream(10);
  const [video] = stream.getVideoTracks();
  video.getCaptureHandle = () => valid ? {origin:location.origin, handle} : null;
  video.getSettings = () => ({displaySurface:'browser'});
  const frames = setInterval(()=>{
    if(video.readyState==='ended') clearInterval(frames);
    ctx.fillStyle='blue'; ctx.fillRect(0,0,800,600);
  },60);
  if (readAudio) {
    const context = new AudioContext();
    oscillator = context.createOscillator();
    oscillator.frequency.value=440;
    const out=context.createMediaStreamDestination();
    oscillator.connect(out); oscillator.start();
    stream.addTrack(out.stream.getAudioTracks()[0]);
  }
  return stream;
};
setInterval(()=>{if(state.playing) state.time += .05;},50);
const run = async () => {
  try {
    window.finish = await startTabReader({onCue:c=>cues.push(c),onStop:s=>stopped.push(s),onStatus:s=>status.push(s)});
    return 'started';
  } catch(error) {
    return error.message;
  }
};
</script>
"""


def main():
    picture = ["今天我们去北京。"]
    audio = []
    failures = []

    def fixture(route):
        req = route.request
        if req.url.endswith("/api/ocr"):
            assert req.headers["content-type"] == "image/jpeg"
            assert req.post_data_buffer.startswith(b"\xff\xd8")
            if picture[0] is None:
                route.fulfill(status=500, json={"error":"OCR unavailable"})
            else:
                route.fulfill(json={"text":picture[0]})
        elif req.url.endswith("/api/asr"):
            assert req.headers["content-type"] == "audio/pcm"
            pcm = req.post_data_buffer
            assert len(pcm) == 16000 * 4 * 2
            assert max(n for n, in struct.iter_unpack("<h", pcm)) > 500
            audio.append(len(pcm))
            route.fulfill(json={"text":"来自音频的字幕"})
    # A Chromium worklet's module request does not go through page.route.
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            js = self.path == "/tab-reader.js"
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if js else "text/html")
            self.end_headers()
            self.wfile.write(SCRIPT.read_bytes() if js else HTML.encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, sync_playwright() as p:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = p.chromium.launch(channel="chrome", headless=True,
                                    args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page(viewport={"width":800, "height":600})
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.set_default_timeout(9000)
        page.route("**/api/*", fixture)
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        assert "Choose this Immersion tab" in page.evaluate("() => {valid=false; return run();}")
        assert page.evaluate("stream.getTracks().every(t=>t.readyState==='ended') && !handle && !crops.length")
        result = page.evaluate("() => {valid=true; return run();}")
        assert result == "started", (result, failures)
        page.wait_for_timeout(550)
        assert not page.evaluate("crops.length")
        page.evaluate("state.playing=true")
        page.wait_for_function("cues.length >= 2")
        assert page.evaluate("Math.round(crops[0][1])===266 && Math.round(crops[0][3])===84 && crops[0][2]===500")
        assert page.evaluate("cues[0].start===cues[1].start && cues[1].end>cues[0].end")
        picture[0] = ""
        page.wait_for_function("cues.some(c=>c.source==='speech')")
        assert len(audio) == 1
        page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
        assert page.evaluate("stream.getTracks().every(t=>t.readyState==='ended') && stopped.length===1 && !handle")
        assert page.evaluate("() => {delete document.hidden; readAudio=false; return run();}") == "started"
        page.evaluate("stream.getVideoTracks()[0].dispatchEvent(new Event('capturehandlechange'));finish()")
        assert page.evaluate("stopped.length===2 && !handle && stream.getVideoTracks()[0].readyState==='ended'")
        picture[0] = None
        assert page.evaluate("run()") == "started"
        page.wait_for_function("stopped.at(-1)==='OCR unavailable'")
        assert page.evaluate("stream.getTracks().every(t=>t.readyState==='ended') && !handle")
        assert not failures, failures
        browser.close()
        server.shutdown()
    print("PASS: current-tab verification, playback gating, crop geometry, cue merging, mono PCM, and cleanup.")


if __name__ == "__main__":
    main()
