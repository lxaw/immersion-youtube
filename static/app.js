'use strict';

const ICONS = {
  play:'<path d="m8 5 11 7-11 7Z"/>',pause:'<path d="M8 5v14M16 5v14"/>',
  bookmark:'<path d="M6 4h12v17l-6-4-6 4Z"/>',history:'<path d="M3 11a9 9 0 1 1 2.5 7M3 4v7h7M12 7v5l3 2"/>',
  keyboard:'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 12h.01M10 12h.01M14 12h.01M18 12h.01M7 16h10"/>',
  youtube:'<rect x="2" y="5" width="20" height="14" rx="4"/><path d="m10 9 5 3-5 3Z"/>',arrow:'<path d="M4 12h16m-6-6 6 6-6 6"/>',
  upload:'<path d="M12 16V3M7 8l5-5 5 5M4 15v5h16v-5"/>',download:'<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',
  previous:'<path d="M6 5v14m12-14L8 12l10 7Z"/>',next:'<path d="M18 5v14M6 5l10 7-10 7Z"/>',
  replay:'<path d="M4 10a8 8 0 1 1 1 8M4 4v6h6"/>',repeat:'<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3"/>',
  headphones:'<path d="M4 13v-2a8 8 0 0 1 16 0v2M4 12H3v8h5v-8Zm16 0h1v8h-5v-8Z"/>',
  transcript:'<path d="M5 5h14M5 10h14M5 15h10M5 20h6"/>',book:'<path d="M12 5C9 3 5 3 2 4v15c3-1 7-1 10 1 3-2 7-2 10-1V4c-3-1-7-1-10 1Zm0 0v15"/>',
  locate:'<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/>',
  cursor:'<path d="m5 3 14 10-7 1-3 7Z"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',check:'<path d="m5 12 4 4L19 6"/>',trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',volume:'<path d="M11 4 6 8H2v8h4l5 4Zm5 4a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>'
};
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.book}</svg>`;
$$('[data-icon]').forEach(element => { element.innerHTML = icon(element.dataset.icon); });

function readStore(key, fallback) {
  try { const value = JSON.parse(localStorage.getItem(key)); return Array.isArray(value) ? value : fallback; } catch { return fallback; }
}
function writeStore(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { toast('Could not save changes. Export your vocabulary to keep a copy.'); }
}

const SAMPLE = [
  ['今天我们一起去探索这座城市。','Today, let’s explore this city together.'],
  ['早上的街道特别安静。','The streets are especially quiet in the morning.'],
  ['我喜欢在这里慢慢地散步。','I like taking a leisurely walk here.'],
  ['路边有一家很小的咖啡店。','There’s a tiny café by the side of the road.'],
  ['老板每天都会和客人聊天。','The owner chats with the customers every day.'],
  ['我点了一杯热咖啡。','I ordered a hot coffee.'],
  ['隔壁的面包店已经开门了。','The bakery next door is already open.'],
  ['一条小路通往河边。','A small path leads to the river.'],
  ['我们沿着河走了十分钟。','We walked along the river for ten minutes.'],
  ['过了这座桥就是火车站。','The train station is just across this bridge.'],
  ['你最喜欢这座城市的什么地方？','What do you like most about this city?'],
  ['下次我们再一起去看看吧。','Let’s explore some more together next time.']
].map(([text,translation], index) => ({start:index*6, end:index*6+5.8, text, translation}));

const state = {
  cues: [], active: -1, videoId: null, metadata: {}, player: null,
  trackId:0, track:'zh', partial:false,
  playerReady:false, playerFailed:false, practice:false, playing:false, time:0, rate:1, loop:false,
  follow:true, pinyin:true, translation:false, listening:false, pauseAfter:false,
  vocabulary:readStore('immersion.words.v1', []).filter(x => x && typeof x.word === 'string' && typeof x.id === 'string'),
  history:readStore('immersion.history.v1', []).filter(x => x && typeof x.id === 'string' && /^[\w-]{11}$/.test(x.id)),
  tokens:new Map(), selectedWord:null, selectedCue:null, lookupId:0, loadId:0, captionId:0, lastSave:0, tab:'transcript', view:'watch'
};
let toastTimer;
function toast(message) { $('#toast').textContent=message; $('#toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer=setTimeout(() => $('#toast').classList.remove('visible'),3800); }
const formatTime = seconds => { seconds=Math.max(0,Math.floor(seconds||0)); return seconds>=3600 ? `${Math.floor(seconds/3600)}:${String(Math.floor(seconds/60)%60).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}` : `${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`; };
async function api(url, options={}) { const response=await fetch(url,options); const data=await response.json(); if(!response.ok) throw Object.assign(new Error(data.error || 'Something went wrong. Please try again.'),{reason:data.reason}); return data; }
async function post(url,data) { return api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}); }

const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('zh',{granularity:'word'}) : null;
function fallbackTokens(text) {
  return (segmenter ? [...segmenter.segment(text)].map(s => s.segment) : [...text]).map(text => ({text, pinyin:'',hanzi:/[\u3400-\u9fff]/.test(text)}));
}
function wordMarkup(text) {
  const tokens=state.tokens.get(text)||fallbackTokens(text);
  return tokens.map(token => {
    if(!token.hanzi) return esc(token.text);
    const saved=state.vocabulary.some(item=>item.word===token.text);
    return `<button class="word${saved?' saved':''}" data-word="${esc(token.text)}" aria-label="Look up ${esc(token.text)}" lang="zh">${toneText(token.text,token.pinyin,true)}</button>`;
  }).join('');
}
function filterSubtitles() {
  const query=$('#subtitle-search').value.trim().toLowerCase();
  let count=0;
  for(const row of $$('#transcript-list .cue')){
    const cue=state.cues[row.dataset.index];
    row.hidden=!!query && ![cue.text,translationText(cue),formatTime(cue.start)].some(field=>field.toLowerCase().includes(query));
    if(!row.hidden) count++;
  }
  $('#match-count').textContent=query?String(count):'';
  $('#no-matches').hidden=!query || count>0;
}

function updateControls() {
  const hasText=!!state.cues.length;
  $('#full-subtitles').hidden=!state.videoId || (hasText && !state.partial);
  $('#save-srt').hidden=!hasText;
  $('#save-srt').textContent=state.partial?'Save partial SRT':'Save SRT';
  $('#save-srt').title=state.partial?'Save all lines available so far':'Save all subtitle lines';
  $('#subtitle-search-field').hidden=!hasText;
  for(const button of $$('#previous-button, #next-button, #replay-button, #loop-button, #pause-toggle, #listening-toggle, #pinyin-toggle, #translation-toggle, #follow-button')){
    button.disabled=!hasText;
  }
  $('#play-button').disabled=$('#playback-rate').disabled=!state.videoId&&!hasText;
  $('#caption-language').disabled=!state.videoId || $('#caption-language').options.length<2;
  if(!hasText){
    $('#subtitle-search').value='';
    $('#no-matches').hidden=true;
    $('#match-count').textContent='';
  }
}

function renderTranscript() {
  updateControls();
  $('#cue-count').textContent=state.cues.length;
  const list=$('#transcript-list');
  if(!state.cues.length){
    if(!state.videoId)list.innerHTML='<div class="transcript-empty">'+icon('transcript')+'<h3>No subtitles</h3><p>Open a video or import an SRT, VTT or TXT file.</p></div>';
    return;
  }
  const scrollTop=list.scrollTop;
  // Preserve existing rows as recognition appends more text. Replacing the
  // entire list repeatedly made long videos lose keyboard focus and scroll.
  if(!list.firstElementChild?.classList.contains('cue')) list.replaceChildren();
  for(const [index,cue] of state.cues.entries()){
    let row=list.children[index];
    if(!row){
      row=document.createElement('div');
      row.className='cue';
      row.dataset.index=index;
      row.setAttribute('role','group');
      list.append(row);
      lineObserver.observe(row);
    }
    row.classList.toggle('active',index===state.active);
    const previous=row.subtitle;
    if(previous && previous.text===cue.text && previous.start===cue.start && previous.translation===cue.translation)continue;
    row.subtitle=cue;
    const timestamp=formatTime(cue.start);
    row.setAttribute('aria-label','Subtitle at '+timestamp);
    row.innerHTML=`<button class="cue-time" data-seek="${index}" aria-label="Play subtitle at ${timestamp}">${timestamp}</button>
      <div class="cue-body"><div class="cue-text" lang="${targetLanguage(cue)==='zh'?'en':'zh'}">${wordMarkup(cue.text)}</div>
      <div class="cue-translation line-translation" id="translation-${index}" hidden></div></div>
      <div class="cue-actions"><button class="line-toggle" aria-expanded="false" aria-controls="translation-${index}">${disclosureIcon}</button>
      <button class="cue-save" data-save-cue="${index}" title="Save sentence" aria-label="Save subtitle sentence">${icon('plus')}</button></div>`;
    syncLine(row,cue);
  }
  while(list.children.length>state.cues.length) {
    lineObserver.unobserve(list.lastElementChild);
    visibleLines.delete(list.lastElementChild);
    list.lastElementChild.remove();
  }
  filterSubtitles();
  list.scrollTop=scrollTop;
  if(state.active>=0) renderCurrent();
}
async function prepareTokens(cues, generation) {
  const texts=[...new Set(cues.map(cue=>cue.text))].filter(text=>!state.tokens.has(text));
  try {
    for(let start=0;start<texts.length;start+=100){
      if(generation!==state.loadId || cues!==state.cues) return;
      const batch=texts.slice(start,start+100);
      const result=await post('/api/tokenize',{texts:batch});
      batch.forEach((text,index)=>state.tokens.set(text,result.tokens[index]));
      if(generation!==state.loadId || cues!==state.cues) return;
      const updated = new Set(batch);
      for(const row of $$('#transcript-list .cue')){
        const text = cues[row.dataset.index]?.text;
        if(updated.has(text)) row.querySelector('.cue-text').innerHTML=wordMarkup(text);
      }
      if(updated.has(cues[state.active]?.text)) renderCurrent();
    }
  } catch { if(generation===state.loadId) toast('Pinyin is unavailable. You can still look up words.'); }
}
function renderCurrent() {
  const cue=state.cues[state.active];
  $('.subtitle-hint').textContent=state.listening?'Subtitles hidden':'Click a Chinese word to look it up.';
  $('.subtitle-hint').hidden=!!cue;
  $('#current-subtitle').innerHTML=cue?wordMarkup(cue.text):'';
  $('#current-subtitle').lang=cue && targetLanguage(cue)==='zh'?'en':'zh';
  syncLine($('#subtitle-strip'),cue,true);
}
function followLine(element,center=false){
  if(!element || element.hidden || !state.follow || state.tab!=='transcript' || state.view!=='watch')return;
  const list=$('#transcript-list');
  if(center || element.offsetTop<list.scrollTop || element.offsetTop+element.offsetHeight>list.scrollTop+list.clientHeight) {
    list.scrollTo({top:element.offsetTop-list.clientHeight/3,behavior:'smooth'});
  }
}
function setActive(index) {
  if(index===state.active)return;
  state.active=index;
  $$('.cue.active').forEach(element=>element.classList.remove('active'));
  const element=$(`.cue[data-index="${index}"]`);
  if(element){element.classList.add('active');followLine(element);}
  renderCurrent();
}
function lastStartedIndex(time) {
  // The last cue that starts before the current time wins when captions overlap.
  let lo=0,hi=state.cues.length-1,found=-1;
  while(lo<=hi){const mid=(lo+hi)>>1;if(state.cues[mid].start<=time){found=mid;lo=mid+1;}else hi=mid-1;}
  return found;
}
function currentIndex(time) {
  const found=lastStartedIndex(time);
  return found>=0&&time<state.cues[found].end?found:-1;
}
function updateTime(time) {
  state.time=time;
  $('#time-display').textContent=formatTime(time);
  const previous=state.cues[state.active];
  if(state.playing&&previous&&time>=previous.end){
    if(state.loop){seek(previous.start);return;}
    if(state.pauseAfter){pause();state.time=previous.end;return;}
  }
  setActive(currentIndex(time));
}
function updatePlayButton() { $('#play-button').innerHTML=icon(state.playing?'pause':'play');$('#play-button').setAttribute('aria-label',state.playing?'Pause':'Play'); }
function pause() { state.playing=false;if(state.playerReady&&state.player?.pauseVideo)state.player.pauseVideo();updatePlayButton(); }
function play() {
  if(!state.videoId&&!state.cues.length)return;
  if(!state.videoId&&!state.practice)startPractice();
  if(state.videoId&&!state.playerReady){toast('Wait for the YouTube player to load.');return;}
  if(state.videoId&&state.playerFailed){toast('This video cannot play here. Open it on YouTube or choose another.');return;}
  if(state.practice&&state.time>=(state.cues.at(-1)?.end||0)) seek(0);
  if(state.pauseAfter){const previous=state.cues.find(c=>Math.abs(c.end-state.time)<.3);if(previous){const next=state.cues[state.cues.indexOf(previous)+1];if(next)seek(next.start);}}
  state.playing=true;if(state.playerReady&&state.videoId)state.player.playVideo();updatePlayButton();
}
function seek(time, shouldPlay=false) {
  const target=Math.max(0,time);state.time=target;
  if(state.playerReady&&state.videoId)state.player.seekTo(target,true);
  setActive(currentIndex(target));$('#time-display').textContent=formatTime(target);
  if(shouldPlay)play();
}
function jumpTo(index) {
  if(!state.cues[index])return;
  if(!state.videoId&&!state.practice)startPractice();
  seek(state.cues[index].start,true);
}
function stepSubtitle(direction) {
  // In a gap, both Previous and Replay refer to the line that just finished.
  const index=state.active>=0 ? state.active+direction : lastStartedIndex(state.time)+Math.max(0,direction);
  jumpTo(Math.max(0,Math.min(index,state.cues.length-1)));
}
function startPractice() {
  if(state.videoId || !state.cues.length) return;
  state.practice=true;
  $('.welcome-content h2').textContent=state.metadata.title || 'Transcript';
  $('.welcome-content p').textContent='Text only · '+state.cues.length+' lines · '+formatTime(state.cues.at(-1).end);
  $('#sample-button').innerHTML=icon('replay')+'Restart transcript';
  seek(0);
}

function selectTab(tab) {
  state.tab=tab;
  ['transcript','dictionary'].forEach(name=>{const active=name===tab;$(`#${name}-tab`).classList.toggle('active',active);$(`#${name}-tab`).setAttribute('aria-selected',active);$(`#${name}-panel`).hidden=!active;});
  if(tab==='transcript')followLine($('.cue.active'));
}
function showView(view) {
  state.view=view;
  ['watch','vocabulary','history'].forEach(name=>$(`#${name}-view`).hidden=name!==view);
  $$('.nav-item').forEach(button=>{
    button.classList.toggle('active',button.dataset.view===view);
    button.setAttribute('aria-pressed',button.dataset.view===view);
  });
  if(view!=='watch')pause();
  if(view==='vocabulary')renderVocabulary();
  if(view==='history')renderHistory();
}

async function lookUp(word, cue) {
  pause();selectTab('dictionary');state.selectedWord=word;state.selectedCue=bilingualContext(cue||state.cues[state.active]);
  const lookupId=++state.lookupId;
  $('#dictionary-input').value=word;
  $('#dictionary-result').innerHTML='<div class="skeleton-line"></div><div class="skeleton-line"></div>';
  try {
    const result=await api('/api/dictionary?word='+encodeURIComponent(word));
    if(lookupId!==state.lookupId)return;
    const context=state.selectedCue;
    const pronunciation=result.entries.map(e=>e.pinyin).filter((v,i,arr)=>arr.indexOf(v)===i).join(' / ');
    const definitions=[...new Set(result.entries.flatMap(entry=>entry.definitions))];
    const pinyin=state.tokens.get(context?.text)?.find(t=>t.text===word)?.pinyin||result.pinyin||pronunciation;
    state.selectedEntry={word,pinyin,definitions,context:context?.text||'',translation:context?.translation||'',start:context?.start||0,videoId:state.videoId,title:state.metadata.title||$('#video-title').textContent};
    const saved=state.vocabulary.some(item=>item.word===word);
    $('#dictionary-result').innerHTML=`<div class="entry-heading"><h2 class="entry-hanzi" lang="zh">${toneText(word,pinyin)}</h2><button class="icon-button" id="pronounce-button" title="Hear pronunciation" aria-label="Hear pronunciation">${icon('volume')}</button></div><div class="entry-pinyin">${esc(pinyin)}</div><div class="entry-label">${definitions.length?'Definitions':'No definition'}</div>${definitions.length?`<ol class="entry-definitions">${definitions.slice(0,16).map(def=>`<li>${esc(def)}</li>`).join('')}</ol>`:`<p style="font-size:12px;line-height:1.9;color:#8e9a82">${result.dictionaryReady?'No exact dictionary entry. Try a shorter word, or select a word in the subtitles.':'Dictionary unavailable. Restart Immersion to try again.'}</p>`}${context?`<div class="entry-label">Sentence</div><div class="entry-context" lang="zh">${esc(context.text)}<small lang="en">${esc(context.translation)}</small></div>`:''}<button class="save-word-button" id="save-word-button">${icon(saved?'check':'bookmark')}${saved?'Saved to vocabulary':'Save word'}</button>`;
    if(context && !context.translation && targetLanguage(context)==='en'){
      const entry=state.selectedEntry;
      resolveLine(context).then(text=>{
        if(lookupId!==state.lookupId || entry!==state.selectedEntry)return;
        entry.translation=text;
        $('.entry-context small').textContent=text;
      }).catch(()=>{});
    }
    $('#save-word-button').addEventListener('click',()=>{saveEntry(state.selectedEntry);$('#save-word-button').innerHTML=icon('check')+'Saved to vocabulary';});
    $('#pronounce-button').addEventListener('click',()=>{
      if(!window.speechSynthesis){toast('Pronunciation is unavailable.');return;}
      speechSynthesis.cancel();const utterance=new SpeechSynthesisUtterance(word);utterance.lang='zh-CN';utterance.rate=.8;
      const voice=speechSynthesis.getVoices().find(voice=>voice.lang.startsWith('zh'));if(voice)utterance.voice=voice;
      utterance.onerror=()=>toast('Add a Mandarin voice in your system speech settings for pronunciation.');speechSynthesis.speak(utterance);
    });
  } catch(error){if(lookupId===state.lookupId)$('#dictionary-result').innerHTML=`<div class="error-state">${esc(error.message)}</div>`;}
}
function saveEntry(entry) {
  if(!entry)return;
  if(state.vocabulary.some(item=>item.word===entry.word)){toast('Already saved.');return;}
  state.vocabulary.unshift({...entry,id:crypto.randomUUID?crypto.randomUUID():String(Date.now()),savedAt:Date.now()});
  writeStore('immersion.words.v1',state.vocabulary);updateCount();toast('Saved to vocabulary.');
}
function saveCue(index) {const cue=bilingualContext(state.cues[index]);if(!cue)return;saveEntry({word:cue.text,pinyin:(state.tokens.get(cue.text)||[]).map(t=>t.pinyin).filter(Boolean).join(' '),definitions:cue.translation?[cue.translation]:[],context:cue.text,translation:cue.translation,start:cue.start,videoId:state.videoId,title:state.metadata.title||'Practice transcript'});}
function updateCount(){
  $('#nav-count').textContent=state.vocabulary.length;
  const saved=new Set(state.vocabulary.map(item=>item.word));
  for(const word of $$('.word')) word.classList.toggle('saved',saved.has(word.dataset.word));
  $('#export-button').disabled=!state.vocabulary.length;
}
function renderVocabulary() {
  const query=$('#vocabulary-search').value.trim().toLowerCase();
  const words=state.vocabulary.filter(item=>[item.word,item.pinyin,...(item.definitions||[]),item.context].join(' ').toLowerCase().includes(query));
  $('#vocabulary-list').innerHTML=words.length?words.map(item=>`<article class="saved-card"><div><h3 lang="zh">${toneText(item.word,item.pinyin)}</h3><div class="saved-pronunciation">${esc(item.pinyin)}</div></div><div><p>${esc((item.definitions||[]).slice(0,4).join('; '))}</p>${item.context?`<p class="saved-context">${esc(item.context)}<br>${esc(item.translation)}</p>`:''}${item.videoId?`<a href="https://www.youtube.com/watch?v=${encodeURIComponent(item.videoId)}&t=${Math.floor(item.start||0)}" target="_blank" rel="noreferrer">${esc(item.title||'Return to video')} · ${formatTime(item.start)} ↗</a>`:''}</div><button class="icon-button" data-delete="${esc(item.id)}" aria-label="Remove ${esc(item.word)}" title="Remove word">${icon('trash')}</button></article>`).join(''):`<div class="empty-state">${icon('bookmark')}<h2>${query?'No words found.':'No saved words'}</h2><p>${query?'Try another word or meaning.':'Click a Chinese word in the subtitles and choose Save word.'}</p><button class="secondary-button" data-return-watch>Back to player ${icon('arrow')}</button></div>`;
}
async function exportVocabulary() {
  if(!state.vocabulary.length){toast('Save a word before exporting.');return;}
  const clean=value=>String(value||'').replace(/[\t\r\n]+/g,' ');
  const lines=['#separator:Tab','#html:true','#notetype:Basic','#deck:Immersion','#columns:Front\tBack'];
  state.vocabulary.forEach(item=>{
    const front=`<div lang="zh" style="font-size:32px">${esc(item.word)}</div>`;
    const back=`<div>${esc(item.pinyin)}</div><p>${esc((item.definitions||[]).join('; '))}</p><p>${esc(item.context)}<br>${esc(item.translation)}</p>${item.videoId?`<a href="https://www.youtube.com/watch?v=${encodeURIComponent(item.videoId)}&t=${Math.floor(item.start||0)}">Watch in context</a>`:''}`;
    lines.push(clean(front)+'\t'+clean(back));
  });
  await saveTextFile('immersion-vocabulary.tsv',lines.join('\n'),'text/tab-separated-values',
    'Saved Anki vocabulary file.', 'Exported. In Anki, choose File → Import and select the TSV file.');
}
async function saveTextFile(name,text,type,saved,downloaded=saved) {
  const saver=window.webkit?.messageHandlers?.saveFile;
  if(saver){
    try {
      if(await saver.postMessage({name,text})) toast(saved);
    } catch { toast('Could not save the file.'); }
    return;
  }
  const url=URL.createObjectURL(new Blob([text],{type:type+';charset=utf-8'}));
  const anchor=document.createElement('a');
  anchor.href=url;
  anchor.download=name;
  anchor.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
  toast(downloaded);
}

function parseVideo(value) {
  value=value.trim();if(/^[\w-]{11}$/.test(value))return value;
  try{const url=new URL(value);if(!['http:','https:'].includes(url.protocol))return null;const host=url.hostname.toLowerCase();let id;if(['youtu.be','www.youtu.be'].includes(host))id=url.pathname.split('/')[1];else if(['youtube.com','www.youtube.com','m.youtube.com','www.youtube-nocookie.com'].includes(host)){const parts=url.pathname.split('/');id=['embed','shorts','live'].includes(parts[1])?parts[2]:url.searchParams.get('v');}return /^[\w-]{11}$/.test(id||'')?id:null;}catch{return null;}
}

let youtubePromise;
function loadYouTubeAPI() {
  if(window.YT?.Player)return Promise.resolve();
  if(youtubePromise)return youtubePromise;
  youtubePromise=new Promise((resolve,reject)=>{
    let settled=false;
    const timeout=setTimeout(()=>{if(!settled){settled=true;youtubePromise=null;reject(new Error('YouTube could not load. Check your connection or content blocker.'));}},18000);
    window.onYouTubeIframeAPIReady=()=>{settled=true;clearTimeout(timeout);resolve();};
    const script=document.createElement('script');script.src='https://www.youtube.com/iframe_api';script.onerror=()=>{if(!settled){settled=true;clearTimeout(timeout);youtubePromise=null;reject(new Error('YouTube could not load. Check your connection or content blocker.'));}};document.head.append(script);
  });return youtubePromise;
}
async function createPlayer(id,start,generation) {
  try {
    await loadYouTubeAPI();if(generation!==state.loadId)return;
    if(state.player){state.player.destroy();state.player=null;}
    if(!$('#youtube-player')){const element=document.createElement('div');element.id='youtube-player';$('#player-card').prepend(element);}
    state.player=new YT.Player('youtube-player',{
      width:'100%',height:'100%',videoId:id,host:'https://www.youtube-nocookie.com',
      playerVars:{origin:location.origin,playsinline:1,rel:0,cc_load_policy:0,start:Math.floor(start)},
      events:{onReady:()=>{if(generation!==state.loadId)return;state.playerReady=true;state.player.setPlaybackRate(state.rate);},onStateChange:event=>{
        if(generation!==state.loadId)return;
        state.playing=event.data===YT.PlayerState.PLAYING;updatePlayButton();
        if(event.data===YT.PlayerState.ENDED){state.playing=false;saveProgress();}
      },onError:event=>{if(generation!==state.loadId)return;state.playing=false;state.playerFailed=true;updatePlayButton();const messages={2:'This video ID is invalid.',5:'This video could not play in your browser.',100:'This video is private, removed, or unavailable.',101:'The creator has disabled embedded playback.',150:'The creator has disabled embedded playback.',153:'YouTube could not verify this player. Try a normal browser window.'};showPlayerError((messages[event.data]||'YouTube could not play this video.')+' You can still study its subtitles.',id);}}
    });
  } catch(error){if(generation===state.loadId)showPlayerError(error.message,id);}
}
function showPlayerError(message,id) {$('#player-error').hidden=false;$('#player-error').innerHTML=esc(message)+` <a href="https://www.youtube.com/watch?v=${encodeURIComponent(id)}" target="_blank" rel="noreferrer">Open on YouTube ↗</a>`;}
async function loadVideo(value,start=0,provided=null) {
  const id=parseVideo(value);
  if(!id){toast('Paste a valid YouTube URL, Shorts link, or video ID.');$('#video-url').focus();return;}
  saveProgress();pause();showView('watch');stopReader();
  resetLineViews();
  const generation=++state.loadId;
  ++state.captionId;
  state.track='zh';state.partial=false;
  $('#reader-mode').value='auto';
  $('#caption-options').hidden=false;
  $('#caption-language').innerHTML='<option value="zh">Mandarin 中文</option>';
  $('#caption-language').disabled=false;
  $('#pasted-transcript').value='';
  $('#source-video').href='https://www.youtube.com/watch?v='+id;
  $('#transcript-list').scrollTop=0;
  $('#subtitle-search').value='';
  state.videoId=id;state.practice=false;state.playerReady=false;state.playerFailed=false;state.metadata={};state.time=start;state.active=-1;state.cues=[];state.selectedCue=null;state.loop=false;$('#loop-button').setAttribute('aria-pressed','false');
  $('#player-welcome').hidden=true;$('#player-error').hidden=true;$('#video-url').value='https://www.youtube.com/watch?v='+id;
  $('#video-info').hidden=false;
  $('#video-title').textContent='Loading video…';
  $('#video-author').textContent='';
  $('#video-badge').textContent='YouTube';
  $('#time-display').textContent=formatTime(start);
  updateControls();
  $('.subtitle-hint').hidden=false;$('#current-subtitle').textContent='';$('#current-translation').textContent='';
  $('#transcript-status').classList.remove('error');$('#transcript-status').textContent='Finding caption tracks…';$('#cue-count').textContent='0';$('#transcript-list').innerHTML='<div class="skeleton-line"></div>'.repeat(5);selectTab('transcript');
  createPlayer(id,start,generation);
  api('/api/metadata?video='+encodeURIComponent(id)).then(metadata=>{
    if(generation!==state.loadId)return;
    if(!metadata.title||metadata.title==='YouTube video')metadata.title=state.metadata.title||'YouTube video';
    state.metadata=metadata;$('#video-title').textContent=metadata.title;$('#video-author').textContent=metadata.author_name||'YouTube';saveProgress();
  }).catch(()=>{if(generation===state.loadId){$('#video-title').textContent='YouTube video';saveProgress();}});
  if(provided){useImported(provided,'YouTube transcript');return;}
  await findCaptions(id,generation);
}
function showCaptionError(message) {
  if(state.cues.length){showReaderStatus(message, false, true);return;}
  $('#cue-count').textContent='0';$('#transcript-status').textContent='Choose a subtitle source';$('#transcript-status').classList.add('error');
  $('#transcript-list').innerHTML=`<div class="error-state caption-recovery"><p>${esc(message)}</p><button id="retry-captions">Read on this Mac</button><button id="paste-captions">Paste YouTube transcript</button><button id="empty-import">Use an SRT, VTT or TXT file</button></div>`;
  $('#retry-captions').onclick=()=>beginReader();
  $('#paste-captions').onclick=openCaptionOptions;
  $('#empty-import').onclick=()=>$('#subtitle-file').click();
}
function saveProgress() {
  if(!state.videoId)return;
  const existing=state.history.find(item=>item.id===state.videoId);
  const item={id:state.videoId,title:state.metadata.title||existing?.title||'YouTube video',author:state.metadata.author_name||existing?.author||'',time:state.time,updatedAt:Date.now()};
  state.history=[item,...state.history.filter(item=>item.id!==state.videoId)].slice(0,40);writeStore('immersion.history.v1',state.history);
}
function renderHistory() {
  $('#history-list').innerHTML=state.history.length?state.history.map(item=>`<button class="history-card" data-resume="${esc(item.id)}"><img src="https://i.ytimg.com/vi/${encodeURIComponent(item.id)}/mqdefault.jpg" alt="" loading="lazy"><div><h3>${esc(item.title)}</h3><p>${esc(item.author)} · Continue at ${formatTime(item.time)}</p></div>${icon('arrow')}</button>`).join(''):`<div class="empty-state">${icon('history')}<h2>No videos in history</h2><p>Videos you open will appear here with your playback position.</p><button class="secondary-button" data-return-watch>Back to player ${icon('arrow')}</button></div>`;
}

$('#video-form').addEventListener('submit',event=>{event.preventDefault();loadVideo($('#video-url').value);});
$('#sample-button').addEventListener('click',()=>{
  if(!state.cues.length){
    state.metadata.title='Sample transcript';
    $('#transcript-status').textContent='Sample transcript · text only';
    replaceCues(SAMPLE.map(cue=>({...cue})));
  }
  selectTab('transcript');
  startPractice();
  play();
});
$('#play-button').addEventListener('click',()=>state.playing?pause():play());
$('#previous-button').addEventListener('click',()=>stepSubtitle(-1));
$('#next-button').addEventListener('click',()=>stepSubtitle(1));
$('#replay-button').addEventListener('click',()=>stepSubtitle(0));
$('#loop-button').addEventListener('click',()=>{state.loop=!state.loop;$('#loop-button').setAttribute('aria-pressed',state.loop);toast(state.loop?'This line will play again.':'Line loop off.');});
$('#playback-rate').addEventListener('change',event=>{state.rate=Number(event.target.value);if(state.playerReady)state.player.setPlaybackRate(state.rate);});
$('#transcript-tab').onclick=()=>selectTab('transcript');$('#dictionary-tab').onclick=()=>selectTab('dictionary');
$('#dictionary-form').onsubmit=event=>{event.preventDefault();const word=$('#dictionary-input').value.trim();if(word)lookUp(word,null);};
$('#pinyin-toggle').onclick=()=>{state.pinyin=!state.pinyin;document.body.classList.toggle('hide-pinyin',!state.pinyin);$('#pinyin-toggle').classList.toggle('active',state.pinyin);$('#pinyin-toggle').setAttribute('aria-pressed',state.pinyin);};
$('#translation-toggle').onclick=()=>{state.translation=!state.translation;overrides.clear();refreshTranslations();$('#translation-toggle').classList.toggle('active',state.translation);$('#translation-toggle').setAttribute('aria-pressed',state.translation);};
$('#listening-toggle').onclick=()=>{state.listening=!state.listening;document.body.classList.toggle('listening',state.listening);$('#listening-toggle').setAttribute('aria-checked',state.listening);refreshTranslations();};
$('#follow-button').onclick=()=>{
  state.follow=!state.follow;
  $('#follow-button').setAttribute('aria-pressed',state.follow);
  if(state.follow)followLine($('.cue.active'),true);
  toast(state.follow?'Following current line.':'Automatic scrolling paused.');
};
$('#pause-toggle').onclick=()=>{
  state.pauseAfter=!state.pauseAfter;
  $('#pause-toggle').setAttribute('aria-pressed',state.pauseAfter);
};
$('#subtitle-search').oninput=()=>{
  filterSubtitles();
  if($('#subtitle-search').value.trim()) $('#transcript-list').scrollTop=0;
  else followLine($('.cue.active'));
};
$$('.nav-item').forEach(button=>button.addEventListener('click',()=>showView(button.dataset.view)));
$('#vocabulary-search').oninput=renderVocabulary;$('#export-button').onclick=exportVocabulary;
$('#caption-language').onchange=()=>{pause();loadCaptions($('#caption-language').value);};
$('#import-button').onclick=()=>$('#subtitle-file').click();
$('#subtitle-file').onchange=async event=>{
  const file=event.target.files[0];if(!file)return;
  if(file.size>2_000_000){toast('Please choose a subtitle file smaller than 2 MB.');event.target.value='';return;}
  const generation=state.loadId;
  try{
    const result=await post('/api/subtitles',{content:await file.text()});
    if(generation!==state.loadId)return;
    if(!result.cues.length)throw new Error('Choose an SRT, VTT or TXT file with timestamps.');
    if(!state.videoId) {
      pause();
      state.practice=false;
      state.metadata.title=file.name;
      $('#subtitle-search').value='';
    }
    useImported(result.cues,file.name+' · imported subtitles');
    if(!state.videoId) startPractice();
  }catch(error){toast(error.message);}event.target.value='';
};
document.addEventListener('click',event=>{
  const word=event.target.closest('[data-word]');
  if(word){const row=word.closest('[data-index]');lookUp(word.dataset.word,row?state.cues[Number(row.dataset.index)]:state.cues[state.active]);return;}
  const save=event.target.closest('[data-save-cue]');if(save){saveCue(Number(save.dataset.saveCue));return;}
  const time=event.target.closest('[data-seek]');if(time){jumpTo(Number(time.dataset.seek));return;}
  const cue=event.target.closest('.cue');
  if(cue || event.target.closest('#subtitle-strip')){
    const index=cue?Number(cue.dataset.index):state.active;
    if(event.target.closest('.retry-line'))syncLine(cue||$('#subtitle-strip'),state.cues[index],true);
    else toggleLine(index);
    return;
  }
  const remove=event.target.closest('[data-delete]');if(remove){state.vocabulary=state.vocabulary.filter(item=>item.id!==remove.dataset.delete);writeStore('immersion.words.v1',state.vocabulary);updateCount();renderVocabulary();toast('Removed from vocabulary.');return;}
  const resume=event.target.closest('[data-resume]');if(resume){const item=state.history.find(item=>item.id===resume.dataset.resume);if(item)loadVideo(item.id,item.time);return;}
  if(event.target.closest('[data-return-watch]'))showView('watch');
});
const dialog=$('#shortcuts-dialog');
const openShortcuts=()=>dialog.showModal();$('#help-button').onclick=openShortcuts;$('#all-shortcuts').onclick=openShortcuts;$('#shortcuts-dialog .dialog-close').onclick=()=>dialog.close();dialog.addEventListener('click',event=>{if(event.target===dialog){const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();}});
document.addEventListener('keydown',event=>{
  if(event.target.matches('input,textarea,select,[contenteditable]')||event.metaKey||event.ctrlKey||event.altKey||document.querySelector('dialog[open]'))return;
  if(event.code==='Space'&&event.target.tagName==='BUTTON')return;
  if(event.key==='?'){event.preventDefault();openShortcuts();return;}
  if(state.view!=='watch')return;
  const actions={' ':()=>state.playing?pause():play(),r:()=>$('#replay-button').click(),',':()=>$('#previous-button').click(),'.':()=>$('#next-button').click(),l:()=>$('#listening-toggle').click(),p:()=>$('#pause-toggle').click(),ArrowLeft:()=>seek(state.time-5),ArrowRight:()=>seek(state.time+5)};
  if(actions[event.key]){event.preventDefault();actions[event.key]();}
});
let lastTick=performance.now();
setInterval(()=>{
  const now=performance.now(),elapsed=Math.min((now-lastTick)/1000,1);lastTick=now;
  if(state.videoId&&state.playerReady){try{updateTime(state.player.getCurrentTime());}catch{}}
  else if(state.practice&&state.playing){updateTime(state.time+elapsed*state.rate);if(state.time>=(state.cues.at(-1)?.end||0)){pause();}}
  if(state.playing&&Date.now()-state.lastSave>5000){state.lastSave=Date.now();saveProgress();}
},100);
window.addEventListener('pagehide',saveProgress);
document.addEventListener('visibilitychange',()=>{if(document.hidden)saveProgress();});
window.immersion={
  focusURL(){
    if(document.querySelector('dialog[open]')) return;
    showView('watch');
    $('#video-url').focus();
    $('#video-url').select();
  },
  importSubtitles(){
    if(document.querySelector('dialog[open]')) return;
    showView('watch');
    $('#subtitle-file').click();
  }
};
$('#line-toggle').innerHTML=disclosureIcon;
updateCount();
renderTranscript();
