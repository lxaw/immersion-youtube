// Run against a running Immersion.app with an existing full transcript.
// This separate, ephemeral WebKit view plays muted and never writes to app history.
import AppKit
import WebKit

guard CommandLine.arguments.count==3, let port=UInt16(CommandLine.arguments[1]),
      CommandLine.arguments[2].range(of: "^[A-Za-z0-9_-]{11}$", options:.regularExpression) != nil
else { print("Usage: swift tests/webkit_check.swift PORT VIDEO_ID"); exit(2) }

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
config.mediaTypesRequiringUserActionForPlayback = []
let web = WKWebView(frame: CGRect(x: 0, y: 0, width: 1250, height: 840), configuration: config)
let window = NSWindow(contentRect: web.frame, styleMask: [.borderless], backing: .buffered, defer: false)
window.contentView = web
window.ignoresMouseEvents = true
window.alphaValue = 0.001
window.orderBack(nil)
let link = "http://127.0.0.1:\(port)/?desktop=1&v=\(CommandLine.arguments[2])"
web.load(URLRequest(url:URL(string:link)!))
let script = """
(() => {
    if(typeof state==='undefined') return 'Loading';
    if(state.playerFailed) return 'Player error ' + document.querySelector('#player-error').textContent;
    if(!state.playerReady || state.partial || state.cues.length<2 ||
       !document.querySelector('.cue .word rt:not(:empty)')) return document.querySelector('#transcript-status').textContent;
    if(getComputedStyle(document.documentElement).colorScheme!=='dark') return 'Expected dark mode';
    if(!document.querySelector('.cue .tone-char[data-tone]')) return 'Missing tones';
    if(!window.testStart){
        const line=state.cues.find(c=>c.start>60 && c.end-c.start>2) || state.cues[0];
        window.testStart=line.start;
        state.player.mute();
        jumpTo(state.cues.indexOf(line));
    }
    const word = document.querySelector('.cue .word');
    if(state.playing && state.player.getCurrentTime()>testStart+.1 && !window.expanded){
        window.expanded=true;
        document.querySelector('.cue .line-toggle').click();
        return 'Expanded translation';
    }
    if(window.expanded && !state.playing && !window.clicked){
        const line=document.querySelector('.cue .translation-text');
        if(!line || line.textContent.includes('Translating'))return 'Waiting for translation';
        if(!line.textContent.trim() || line.querySelector('.retry-line'))return 'Empty translation';
        window.testTranslation=line.textContent;
        window.clicked=word.dataset.word;
        word.click();
    }
    const entry=document.querySelector('.entry-definitions');
    if(entry && !state.playing && !document.querySelector('#save-srt').hidden &&
       document.querySelectorAll('.cue').length===state.cues.length){
        return ['PASS',state.cues.length,document.querySelector('#transcript-status').textContent,
                state.player.getCurrentTime(),window.clicked,entry.textContent.slice(0,55),window.testTranslation].join(' | ');
    }
    return [state.cues.length, state.player.getCurrentTime(),state.playing,window.clicked].join(' ');
})()
"""
var status = ""
Timer.scheduledTimer(withTimeInterval: 0.45, repeats:true) { _ in
    web.evaluateJavaScript(script) { result, error in
        let value = (result as? String) ?? String(describing:error)
        if value != status { status=value; print(value); fflush(stdout) }
        if value.hasPrefix("PASS") { exit(0) }
    }
}
DispatchQueue.main.asyncAfter(deadline:.now()+45) { print("Timed out"); exit(1) }
app.run()
