// Dedicated, muted WebKit playback for the local subtitle worker.
import Cocoa
import WebKit

let args = CommandLine.arguments
guard args.count == 6, args[1].range(of:"^[A-Za-z0-9_-]{11}$",options:.regularExpression) != nil,
      let port=UInt16(args[2]), let start=Double(args[3]), start.isFinite, start >= 0,
      ["auto","picture","speech"].contains(args[4]), let parent=Int32(args[5]) else { exit(2) }
let identifier=args[1]
let mode=args[4]
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
config.mediaTypesRequiringUserActionForPlayback = []
let world=WKContentWorld.world(name:"ImmersionSubtitleWorker")
var lastUpdate=Date()
var terminated=false
func end(_ code:Int32) {
    if terminated {return}
    terminated=true
    exit(code)
}
final class Receiver:NSObject,WKScriptMessageHandler {
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage){
        guard let source=message.frameInfo.request.url,
            source.scheme=="https",source.host=="www.youtube-nocookie.com",
            source.path=="/embed/"+identifier else {return}
        if message.name=="requestPlay" {
            // WebKit refuses even muted autoplay in some states, such as Low
            // Power Mode. A script evaluated by the app counts as a user gesture.
            message.webView?.evaluateJavaScript("document.querySelector('video')?.play().catch(()=>{});0",
                                                in:message.frameInfo,in:world)
            return
        }
        guard let body=message.body as? String,body.utf8.count<2_000_000 else {return}
        lastUpdate=Date()
        print(body)
        fflush(stdout)
    }
}
let receiver=Receiver()
for name in ["sendSample","requestPlay"] {
    config.userContentController.add(receiver, contentWorld:world, name:name)
}
let script = #"""
(() => {
  if(location.origin!=='https://www.youtube-nocookie.com' || location.pathname!=='/embed/\#(identifier)') return;
  const emit=data=>window.webkit.messageHandlers.sendSample.postMessage(JSON.stringify(data));
  const mode='\#(mode)', start=\#(start);
  const canvas=document.createElement('canvas');
  let last=start-.5, first=true, done=false, audio=null, samples=[], audioStart=0;
  let started=false, retries=0, silentPackets=0, heardAudio=false;
  let lastCorrection=0, lastPlay=-1000;
  const finish=data=>{done=true;emit(data)};
  // Some videos give the embedded player a complete timed-text file, even
  // when the separate transcript service is unavailable. Only read unsegmented
  // Chinese tracks the player actually requested in this session.
  const checked=new Set();
  async function checkTrack(){
    if(done || mode!=='auto')return;
    for(const item of performance.getEntriesByType('resource')){
      if(!item.name.includes('/api/timedtext?') || checked.has(item.name))continue;
      checked.add(item.name);
      const url=new URL(item.name), p=url.searchParams;
      if(url.origin!==location.origin || url.pathname!=='/api/timedtext' ||
         p.get('v')!=='\#(identifier)' || !/^(zh|cmn)(-|$)/i.test(p.get('lang')) ||
         p.has('tlang') || p.has('sq') || p.get('fmt')!=='json3') continue;
      try {
        const response=await fetch(url,{cache:'force-cache',mode:'same-origin',redirect:'error'});
        if(!response.ok)continue;
        const file=await response.text();
        if(file.length>1600000)continue;
        const track=JSON.parse(file), duration=document.querySelector('video')?.duration;
        if(!done && Number.isFinite(duration) && duration>0 && Array.isArray(track.events)){
          emit({track,generated:p.get('kind')==='asr',duration,title:document.title});
        }
      }catch{} // Continue reading individual lines.
    }
  }
  if(mode==='auto')setInterval(checkTrack,1000);
  function prepareAudio(v){
    audioStart=v.currentTime;
    try {
      const ctx=new AudioContext({sampleRate:16000});
      const source=ctx.createMediaElementSource(v), sink=ctx.createScriptProcessor(2048,1,1);
      const gain=ctx.createGain(); gain.gain.value=0;
      source.connect(sink).connect(gain).connect(ctx.destination);
      audio={ctx,source,sink,gain};
      ctx.resume().catch(()=>{});
      sink.onaudioprocess=e=>{
        if(v.paused || v.seeking || v.readyState<2 || samples.length>144000)return;
        for (const n of e.inputBuffer.getChannelData(0))
          samples.push(Math.min(32767,Math.max(-32768,Math.round(n*32768))));
      };
    } catch {audio=false;}
  }
  function addAudio(packet,t){
    if(!audio || t-audioStart<4.3 && !packet.ended) return;
    // WebKit can supply a functioning AudioContext but only zeros for MSE
    // streams. Avoid a real-time wait for a silent track.
    if(!heardAudio && !samples.some(n=>n!==0)){
      if(++silentPackets>=3 || packet.ended){
        audio.sink.onaudioprocess=null;
        audio=false;
      }
      samples=[];audioStart=t;
      return;
    }
    heardAudio=true;
    const bytes=new Uint8Array(new Int16Array(samples).buffer);
    let binary='';
    for(let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    packet.audio=btoa(binary);
    packet.audioStart=audioStart;
    samples=[];audioStart=t;
  }
  setInterval(()=>{
    if(done)return;
    const v=document.querySelector('video');
    if(!v || !isFinite(v.duration) || v.duration<=0 || document.querySelector('.ad-showing,.ad-interrupting'))return;
    const t=v.currentTime, duration=v.duration;
    if(v.seeking || (v.readyState<2 && !v.ended))return;
    if(first) {
      first=false;
      if(start>0 && start<duration && Math.abs(t-start)>.8){v.currentTime=start;return;}
    }
    if(v.ended && duration-last<2) {
      const packet={ended:true,time:duration,duration};addAudio(packet,duration);
      finish(packet);return;
    }
    if (t>last+1.9 || t<last-1.5) {
      if (performance.now()-lastCorrection<650)return;
      lastCorrection=performance.now();
      if (++retries>6) {finish({error:"The video skipped an unread section. Resume to retry it."});return;}
      v.currentTime=Math.max(start,last+.3);
      samples=[];audioStart=v.currentTime;
      return;
    }
    if(v.paused){
      if(performance.now()-lastPlay<500)return;
      lastPlay=performance.now();
      v.play().catch(error=>{
        if(error.name==='NotAllowedError')window.webkit.messageHandlers.requestPlay.postMessage(null);
      });
      return;
    }
    if(t<start-.1 || t-last<.45 || !v.videoWidth)return;
    if(!started){
      started=true;
      if(mode!=='picture')prepareAudio(v);
    }
    if(audio && audio.ctx.state==='running' && v.muted && !audio.unmuted){
      // The audio has already been connected through the zero-gain sink.
      v.muted=false;
      audio.unmuted=true;
    }
    const speed=mode==='picture' || audio===false ? 5 : 1.5;
    if(v.playbackRate!==speed)try{v.playbackRate=speed;}catch{}
    const packet={time:t,duration,title:document.title};
    if(mode!=='speech'){
      const line=[...document.querySelectorAll('.ytp-caption-segment')].map(x=>x.textContent).join(' ').trim();
      if(/[\u3400-\u9fff]/.test(line))packet.text=line;
      else {
        try {
          const width=v.videoWidth, height=v.videoHeight, crop=Math.round(height*.28);
          canvas.width=Math.min(width,1280);
          canvas.height=Math.round(crop*canvas.width/width);
          canvas.getContext('2d').drawImage(v,0,height-crop,width,crop,0,0,canvas.width,canvas.height);
          packet.image=canvas.toDataURL('image/jpeg',.92).split(',')[1];
        } catch {packet.pictureError=true;}
      }
    }
    if(mode!=='picture'){addAudio(packet,t);packet.audioError=audio===false;}
    last=t;retries=0;
    emit(packet);
  },60);
})();
"""#
config.userContentController.addUserScript(WKUserScript(source:script,injectionTime:.atDocumentEnd,forMainFrameOnly:false,in:world))
let window=NSWindow(contentRect:NSRect(x:0,y:0,width:1152,height:648),styleMask:[.borderless],backing:.buffered,defer:false)
window.ignoresMouseEvents=true
window.isExcludedFromWindowsMenu=true
window.alphaValue=0.001
let view=WKWebView(frame:NSRect(x:0,y:0,width:1152,height:648),configuration:config)
window.contentView=view
window.orderBack(nil)
let html="""
<!doctype html><html><body style="margin:0"><iframe width="1152" height="648" allow="autoplay" src="https://www.youtube-nocookie.com/embed/\(identifier)?autoplay=1&mute=1&playsinline=1&start=\(Int(start))&cc_load_policy=1&cc_lang_pref=zh"></iframe></body></html>
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1:\(port)/"))
let activity=ProcessInfo.processInfo.beginActivity(options:[.userInitiatedAllowingIdleSystemSleep],reason:"Read video subtitles")
Timer.scheduledTimer(withTimeInterval:1,repeats:true){_ in
    if getppid() != parent {end(1)}
    if Date().timeIntervalSince(lastUpdate)>30 {end(3)}
}
app.run()
