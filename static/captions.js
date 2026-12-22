'use strict';

// Direct captions, the local reader and imports share the same study controls.
// A generation belongs to one player. A captionId belongs to one track.
let reading = null;
let tabSession = null;

function stopReader() {
  $('#full-subtitles').disabled=false;
  if (tabSession) {
    const session = tabSession;
    tabSession = null;
    session.stop?.();
  }
  if (!reading) return;
  const current = reading;
  reading = null;
  clearTimeout(current.timer);
  if (current.job) post('/api/reader', {video:current.video, action:'stop', job:current.job}).catch(()=>{});
}

function setCaptionSource(partial, track='zh') {
  state.partial=partial;
  state.track=track;
  $('#caption-language').value=track;
}

function replaceCues(cues, partial=false, track='zh') {
  setCaptionSource(partial,track);
  state.cues = cues;
  state.active = -1;
  renderTranscript();
  setActive(currentIndex(state.time));
  renderCurrent();
  prepareTokens(cues, state.loadId);
}

function useImported(cues, label) {
  stopReader();
  resetLineViews();
  const menu=$('#caption-language');
  if(menu.options.length===1){
    const hasChinese=cues.some(row=>/[\u3400-\u9fff]/.test(row.text));
    menu.options[0].text=hasChinese?'Mandarin 中文':'English';
  }
  ++state.captionId;
  const status = $('#transcript-status');
  status.classList.remove('error');
  status.textContent = label;
  replaceCues(cues);
  selectTab('transcript');
  $('#captions-dialog').close();
  toast('Imported ' + cues.length + ' subtitle lines.');
}

function showReaderStatus(message, running, error=false) {
  const status = $('#transcript-status');
  status.classList.toggle('error',error);
  status.innerHTML = '<span class="recognition-status"></span><button class="caption-link"></button>';
  status.firstChild.textContent = message;
  const button = status.lastChild;
  button.textContent = running ? 'Stop' : 'Options';
  button.onclick = running ? () => {
    stopReader();
    ++state.captionId;
    if (state.cues.length) showReaderStatus(state.partial?'Scan paused · partial subtitles':'Scan stopped', false);
    else showCaptionError('Local recognition paused.');
  } : openCaptionOptions;
}

function openCaptionOptions() {
  $('#paste-error').textContent = '';
  $('#reader-options').hidden = !state.videoId;
  $('#tab-options').hidden = !canReadTab();
  $('#choose-media').hidden = !window.webkit?.messageHandlers?.chooseMedia || !window.immersionSession;
  $('#captions-dialog').showModal();
}

async function findCaptions(video, generation) {
  const request = state.captionId;
  const trackId = ++state.trackId;
  const saved = await post('/api/reader', {video, action:'cached'}).catch(()=>null);
  if (generation!==state.loadId || request!==state.captionId || trackId!==state.trackId) return;
  if (saved?.cues?.length) {
    displayReading(saved);
    if (saved.complete) return;
  }
  await loadCaptions('zh', true);
}

function trackSelector(track) {
  return track.selector || (track.generated?'asr:':'manual:')+(track.code || track.language);
}

async function loadCaptions(language, automatic=false) {
  const video=state.videoId;
  if (!video) return;
  // Keep a running scan and its text until the requested track is available.
  const request=++state.trackId, source=state.captionId;
  const current=()=>request===state.trackId && source===state.captionId;
  const menu=$('#caption-language');
  if (!reading && !tabSession) {
    $('#transcript-status').classList.remove('error');
    $('#transcript-status').textContent=state.partial?'Partial subtitles · checking YouTube…':'Checking YouTube captions…';
  }
  try {
    const result=await api('/api/transcript?'+new URLSearchParams({video,lang:language}));
    if (!current()) return;
    const selected=trackSelector(result);
    if (result.cues.length || !state.cues.length) {
      menu.replaceChildren(new Option('Mandarin 中文','zh'));
      for (const track of result.tracks || []) {
        menu.add(new Option(track.name+(track.generated?' · auto':' · creator'),trackSelector(track)));
      }
      if (result.cues.length && !Array.from(menu.options).some(option=>option.value===selected)) {
        menu.add(new Option(result.language || language,selected));
      }
    }
    if (!result.cues.length) {
      if (automatic && language==='zh' && !state.cues.length &&
          result.tracks?.some(t=>/^en(-|$)/i.test(t.code))) {
        return loadCaptions('en',true);
      }
      throw new Error(language==='asr:zh'?'No auto-generated Mandarin captions are available.':
        result.message || 'No matching YouTube caption track was available.');
    }
    stopReader();
    resetLineViews();
    ++state.captionId;
    $('#transcript-status').classList.remove('error');
    $('#transcript-status').textContent=result.generated?'YouTube · auto-generated captions':'YouTube · creator captions';
    replaceCues(result.cues,false,selected);
  } catch (error) {
    if (!current()) return;
    menu.value=state.track;
    updateControls();
    if (automatic && (state.partial || !['VideoUnavailable','AgeRestricted'].includes(error.reason))) {
      return beginReader();
    }
    const message=error.message+(state.cues.length?' Current subtitles kept.':'');
    if (reading || tabSession) toast(message);
    else showCaptionError(message);
  }
}

function readerProgress(result) {
  if (result.complete) return '100%';
  if (!result.duration || !Array.isArray(result.coverage)) return formatTime(result.position);
  // The server returns merged ranges. A saved section late in the video does
  // not imply the earlier part of the video has already been scanned.
  const scanned=result.coverage.reduce((sum,[start,end])=>sum+Math.max(0,end-start),0);
  return Math.min(99,Math.floor(100*scanned/result.duration))+'%';
}

function displayReading(result) {
  const lineCount = result.cues.length;
  const progress = readerProgress(result);
  const source = {picture:'On-screen Chinese', speech:'Mandarin speech', youtube:'YouTube captions',
    'youtube-auto':'YouTube · auto-generated captions'}[result.source];
  if (result.title && (!state.metadata.title || state.metadata.title === 'YouTube video')) {
    state.metadata.title = result.title;
    $('#video-title').textContent = result.title;
  }
  if (lineCount) {
    const previous = state.cues;
    if (lineCount !== previous.length || result.cues.some((row,i) =>
        row.text!==previous[i].text || row.start!==previous[i].start || row.translation!==previous[i].translation)) {
      replaceCues(result.cues,!result.complete);
    } else {
      setCaptionSource(!result.complete);
      updateControls();
      result.cues.forEach((row,i) => previous[i].end=row.end);
      setActive(currentIndex(state.time));
    }
  }
  if (result.error) {
    showCaptionError((lineCount?'Partial · '+progress+' scanned. ':'')+result.error);
    return;
  }
  if (result.complete && lineCount) {
    $('#transcript-status').classList.remove('error');
    $('#transcript-status').textContent=(source || 'Generated on this Mac')+' · 100% · saved';
    return;
  }
  if (result.running) {
    const status = (result.phase || source || 'Scanning video')+' · '+progress+
      (result.duration?' · '+formatTime(result.position)+' / '+formatTime(result.duration):'');
    showReaderStatus(status, true);
    if (!state.cues.length && !$('#reader-waiting')) {
      $('#transcript-list').innerHTML =
        '<div id="reader-waiting"><span class="reading-indicator"></span>' +
        '<h3>Generating subtitles</h3><p>Lines appear as the scan progresses. Keep Immersion open until it finishes.</p>' +
        '<button class="caption-link" id="paste-captions">Paste a transcript instead</button>' +
        '<button class="caption-link" id="empty-import">Import a subtitle file</button></div>';
      $('#paste-captions').onclick=openCaptionOptions;
      $('#empty-import').onclick=()=>$('#subtitle-file').click();
    }
  } else if (lineCount) {
    showReaderStatus('Partial · '+progress+' scanned', false);
  } else {
    showCaptionError('The reader did not find any Mandarin lines.');
  }
}

async function beginReader(mode='auto', action='full', path=null) {
  const video = state.videoId;
  if (!video) return;
  stopReader();
  $('#full-subtitles').disabled=true;
  const task = {video, token:++state.captionId};
  reading = task;
  const current = () => task === reading && state.videoId === video && task.token === state.captionId;
  const poll = async action => {
    try {
      const result = action==='file'
        ? await api('/api/local-media', {
            method:'POST',
            headers:{'Content-Type':'application/json','X-Immersion-Session':window.immersionSession},
            body:JSON.stringify({video,path,mode})
          })
        : await post('/api/reader', {action, video, mode, position:0, job:task.job});
      if (!current()) {
        if(action !== 'status' && result.running && reading?.video!==video) post('/api/reader',{video,job:result.job,action:'stop'}).catch(()=>{});
        return;
      }
      task.job = result.job;
      displayReading(result);
      if (result.running) task.timer = setTimeout(()=>poll('status'), 1100);
      else {
        reading=null;
        $('#full-subtitles').disabled=false;
      }
    } catch (error) {
      if (!current()) return;
      stopReader();
      showCaptionError(error instanceof TypeError?'Could not reach the local reader. Restart Immersion or paste a transcript.':error.message);
    }
  };
  showReaderStatus(path?'Opening file…':'Starting full scan…',true);
  await poll(action);
}

function canReadTab() {
  return typeof startTabReader === 'function' && !!navigator.mediaDevices?.getDisplayMedia &&
         !!navigator.mediaDevices?.setCaptureHandleConfig;
}

async function readCurrentTab() {
  $('#captions-dialog').close();
  selectTab('transcript');
  stopReader();
  ++state.captionId;
  const tab = {saved:state.cues.slice()};
  tabSession = tab;
  const onStop = message => {
    if (tabSession !== tab) return;
    tabSession = null;
    showCaptionError(message || 'Tab reading ended.');
  };
  const onStatus = message => {
    if (tabSession === tab) showReaderStatus(message,true);
  };
  const onCue = cue => {
    if (tabSession !== tab) return;
    // Retain complete lines already read from unobscured, full-size frames.
    if (tab.saved.some(row=>row.start < cue.end && row.end > cue.start)) return;
    const rows = state.cues.filter(row=>row.start<cue.start || row.start>=cue.end);
    const preceding = rows.find(row=>row.start<cue.start && row.end>cue.start);
    if(preceding) preceding.end=cue.start;
    rows.push(cue);
    rows.sort((a,b)=>a.start-b.start);
    if(rows.length===state.cues.length && rows.every((row,i)=>row.start===state.cues[i].start && row.text===state.cues[i].text)){
      for (const [i,row] of rows.entries()) state.cues[i].end=row.end;
      setActive(currentIndex(state.time));
    } else replaceCues(rows,true);
  };
  try {
    tab.stop = await startTabReader({onStatus,onCue,onStop});
    if (tabSession!==tab) tab.stop();
    else if (!state.cues.length) $('#transcript-list').textContent = '';
  } catch (error) {
    onStop(error.message);
  }
}

function srtTime(ms) {
  const two=n=>String(Math.floor(n)).padStart(2,'0');
  return two(ms/3600000)+':'+two(ms/60000%60)+':'+two(ms/1000%60)+','+
    String(ms%1000).padStart(3,'0');
}

function saveSubtitles() {
  if (!state.cues.length) return;
  const text=state.cues.map((cue,index)=>{
    const start=Math.max(0,Math.round(cue.start*1000));
    const end=Math.max(start+1,Math.round(cue.end*1000));
    return (index+1)+'\n'+srtTime(start)+' --> '+srtTime(end)+'\n'+cue.text.trim().replace(/[\r\n]+/g,'\n');
  }).join('\n\n')+'\n';
  const name=(state.videoId || 'immersion')+(state.partial?'-partial':'')+'.srt';
  return saveTextFile(name,text,'application/x-subrip',
    (state.partial?'Saved partial subtitles':'Saved subtitles')+' · '+state.cues.length+' lines');
}

async function chooseMedia() {
  const generation=state.loadId;
  const picker=window.webkit?.messageHandlers?.chooseMedia;
  if (!picker || !window.immersionSession || !state.videoId) return;
  let path;
  try {
    path=await picker.postMessage({});
  } catch {
    $('#captions-dialog').close();
    toast('Could not open the file picker.');
    return;
  }
  if (!path || generation!==state.loadId) return;
  $('#captions-dialog').close();
  selectTab('transcript');
  await beginReader($('#reader-mode').value,'file',path);
}

$('#choose-media').onclick=chooseMedia;
$('#save-srt').onclick=saveSubtitles;
$('#full-subtitles').onclick=()=>{
  selectTab('transcript');
  beginReader();
};
$('#use-tab').onclick=readCurrentTab;
window.addEventListener('pagehide',stopReader);

$('#caption-options').onclick = openCaptionOptions;
$('#close-captions').onclick = () => $('#captions-dialog').close();
$('#choose-file').onclick = () => {
  $('#captions-dialog').close();
  $('#subtitle-file').click();
};
for (const [id,language] of [['#direct-track','zh'],['#auto-track','asr:zh']]) {
  $(id).onclick = () => {
    $('#captions-dialog').close();
    selectTab('transcript');
    loadCaptions(language);
  };
}
$('#read-here').onclick = () => {
  $('#captions-dialog').close();
  selectTab('transcript');
  beginReader($('#reader-mode').value,'restart');
};
$('#paste-form').onsubmit = async event => {
  event.preventDefault();
  const generation = state.loadId;
  try {
    const result = await post('/api/subtitles', {content:$('#pasted-transcript').value});
    if (generation!==state.loadId) return;
    if (!result.cues.length) throw new Error('Include the timestamps beside each line, such as 0:00 and 0:04.');
    useImported(result.cues, 'Pasted transcript');
    $('#pasted-transcript').value='';
  } catch (error) {
    $('#paste-error').textContent=error.message;
  }
};

// Send to Immersion runs in the browser's isolated extension world. Only
// accept same-page messages with sorted, finite, bounded caption data.
window.addEventListener('message', event => {
  if (event.source !== window || event.origin !== location.origin ||
      event.data?.type !== 'immersion:youtube-transcript') return;
  const {videoId, cues} = event.data;
  if (typeof videoId !== 'string' || !/^[\w-]{11}$/.test(videoId) ||
      !Array.isArray(cues) || !cues.length || cues.length > 20000) return;
  let chars = 0;
  for (const [i, cue] of cues.entries()) {
    if (!cue || typeof cue.text !== 'string' || !cue.text.trim() || cue.text.length > 5000 ||
        (chars += cue.text.length) > 2_000_000 || !Number.isFinite(cue.start) ||
        !Number.isFinite(cue.end) || cue.start<0 || cue.end<=cue.start ||
        (i && cue.start < cues[i-1].start)) return;
  }
  const clean = cues.map(({start,end,text})=>({start,end,text,translation:''}));
  if (videoId !== state.videoId) loadVideo(videoId, 0, clean);
  else {showView('watch');useImported(clean, 'YouTube transcript');}
  window.postMessage({type:'immersion:transcript-received', videoId}, location.origin);
});

const linkedVideo = new URLSearchParams(location.search).get('v');
if (linkedVideo && parseVideo(linkedVideo)) {
  const previous = state.history.find(item=>item.id===linkedVideo);
  loadVideo(linkedVideo, previous?.time || 0);
}
