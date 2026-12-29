'use strict';

// Keep a single hit target for the word, but resolve each character's
// color from its own syllable, including ü and decomposed diacritics.
const toneMarks = {'\u0304':1,'\u0301':2,'\u030c':3,'\u0300':4};
function toneNumber(syllable) {
  const digit=syllable.match(/[1-4]$/)?.[0];
  if(digit) return Number(digit);
  for(const char of syllable.normalize('NFD')) if(toneMarks[char]) return toneMarks[char];
  return 5;
}

function toneText(text, pinyin='', ruby=false) {
  const han=/[\u3400-\u9fff]/;
  const syllables=pinyin.split(' ');
  if(!pinyin || syllables.length!==[...text].filter(char=>han.test(char)).length) return esc(text);
  let i=0;
  return [...text].map(char=>{
    if(!han.test(char)) return esc(char);
    const reading=syllables[i++];
    if(!reading) return esc(char);
    const tone=toneNumber(reading);
    const base='<span class="tone-char" data-tone="'+tone+'" title="'+esc(reading)+'">'+esc(char)+'</span>';
    return ruby ? '<ruby>'+base+'<rt>'+esc(reading)+'</rt></ruby>' : base;
  }).join('');
}

const disclosureIcon='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
const overrides=new Set();
const translations=new Map();
const pendingLines=new Map();

function targetLanguage(cue) {
  if(cue.translationLanguage) return cue.translationLanguage;
  if(cue.translation) return /[\u3400-\u9fff]/.test(cue.translation) ? 'zh' : 'en';
  if(/^(?:manual:|asr:)?en(-|$)/i.test(state.track)) return 'zh';
  return /[\u3400-\u9fff]/.test(cue.text) ? 'en' : 'zh';
}
function lineKey(cue) { return cue.start+'|'+cue.text; }
function translationKey(cue) { return targetLanguage(cue)+'|'+cue.text; }
function translationText(cue) {
  return cue?.translation || (cue && translations.get(translationKey(cue))) || '';
}
function bilingualContext(cue) {
  if(!cue) return null;
  const translated=translationText(cue);
  if(translated && targetLanguage(cue)==='zh'){
    return {...cue,text:translated,translation:cue.text,translationLanguage:'en'};
  }
  return {...cue,translation:translated};
}

async function resolveLine(cue) {
  const known=translationText(cue);
  const target=targetLanguage(cue);
  if(known && (target==='en'||state.tokens.has(known)))return known;
  const key=translationKey(cue)+'|'+(cue.translation||'');
  if(pendingLines.has(key))return pendingLines.get(key);
  const fetchLine=async()=>{
    if(known) {
      const result=await post('/api/tokenize',{texts:[known]});
      state.tokens.set(known,result.tokens[0]);
      return known;
    }
    const result=await post('/api/translate',{text:cue.text,source:target==='zh'?'en':'zh',target});
    if(result.tokens)state.tokens.set(result.text,result.tokens);
    translations.set(translationKey(cue),result.text);
    if(translations.size>800)translations.delete(translations.keys().next().value);
    return result.text;
  };
  const pending=fetchLine().finally(()=>pendingLines.delete(key));
  pendingLines.set(key,pending);
  return pending;
}

function translationOpen(cue) {
  return !state.listening && state.translation!==overrides.has(lineKey(cue));
}

function fillTranslation(panel, cue) {
  const lang=targetLanguage(cue);
  const text=translationText(cue);
  const label=lang==='zh'?'Mandarin':'English';
  panel.lang=lang;
  panel.innerHTML='<span class="line-language" lang="en">'+label+'</span><div class="translation-text">'+
    (text ? (lang==='zh'?wordMarkup(text):esc(text)) : 'Translating…')+'</div>';
  if(text && (lang!=='zh' || state.tokens.has(text)))return;
  const slot=panel.lastElementChild;
  resolveLine(cue).then(result=>{
    if(!slot.isConnected || panel.hidden)return;
    slot.innerHTML=lang==='zh'?wordMarkup(result):esc(result);
    if($('#subtitle-search').value.trim())filterSubtitles();
  }).catch(()=>{
    if(!slot.isConnected || panel.hidden)return;
    if(!text)slot.innerHTML='Translation unavailable. <button class="retry-line">Retry</button>';
  });
}

// Automatically translate only visible rows when bilingual mode is enabled.
const visibleLines=new Set();
const lineObserver=new IntersectionObserver(entries=>{
  for(const {target:row,isIntersecting} of entries){
    if(!row.isConnected || !isIntersecting){visibleLines.delete(row);continue;}
    visibleLines.add(row);
    if(row.subtitle && translationOpen(row.subtitle)) syncLine(row,row.subtitle);
  }
},{root:document.querySelector('#transcript-list')});

function syncLine(container,cue,force=false) {
  const toggle=container.querySelector('.line-toggle');
  const panel=container.querySelector('.line-translation');
  const open=!!cue && translationOpen(cue);
  toggle.hidden=!cue || state.listening;
  toggle.setAttribute('aria-expanded',String(open));
  toggle.setAttribute('aria-label',(open?'Hide':'Show')+' translation'+(cue?' at '+formatTime(cue.start):''));
  toggle.title=open?'Hide translation':'Show translation';
  panel.hidden=!open;
  if(!open){
    panel.replaceChildren();
    return;
  }
  if(force || !panel.hasChildNodes()){
    if(force || container.id==='subtitle-strip' || visibleLines.has(container) ||
       (translationText(cue) && targetLanguage(cue)==='en')){
      fillTranslation(panel,cue);
    }
  }
}

function refreshTranslations() {
  for (const row of $$('#transcript-list .cue'))syncLine(row,row.subtitle);
  renderCurrent();
}

function toggleLine(index) {
  const cue=state.cues[index];
  if(!cue || state.listening)return;
  const key=lineKey(cue);
  if(!translationOpen(cue))pause();
  if(overrides.has(key))overrides.delete(key);
  else overrides.add(key);
  const row=$('#transcript-list').children[index];
  syncLine(row,cue,true);
  if(index===state.active)syncLine($('#subtitle-strip'),cue,true);
  if(translationOpen(cue) && !row.hidden && state.tab==='transcript'){
    const list=$('#transcript-list');
    if(row.offsetTop+row.offsetHeight>list.scrollTop+list.clientHeight){
      list.scrollTop=Math.max(row.offsetTop+row.offsetHeight-list.clientHeight,row.offsetTop-list.clientHeight/2);
    }
  }
}

function resetLineViews() {
  overrides.clear();
  visibleLines.clear();
  lineObserver.disconnect();
  document.querySelector('#transcript-list').replaceChildren();
  syncLine($('#subtitle-strip'),null);
}
