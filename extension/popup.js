'use strict';

const appUrl = 'http://127.0.0.1:8766/';
const statusLine = document.querySelector('#status');
const retryButton = document.querySelector('#retry');

// Runs in Chrome's isolated world on the local Immersion page.
async function deliverTranscript(payload) {
  if (location.origin !== 'http://127.0.0.1:8766' || location.pathname !== '/' ||
      !document.querySelector('#transcript-list') || !document.querySelector('#player-card')) return false;
  return new Promise(resolve => {
    function finish(accepted) {
      clearTimeout(timer);
      window.removeEventListener('message', onMessage);
      resolve(accepted);
    }
    function onMessage(event) {
      if (event.source === window && event.origin === location.origin &&
          event.data?.type === 'immersion:transcript-received' && event.data.videoId === payload.videoId) {
        finish(true);
      }
    }
    const timer = setTimeout(() => finish(false), 1500);
    window.addEventListener('message', onMessage);
    window.postMessage(payload, location.origin);
  });
}

async function openInImmersion(videoId, cues) {
  // Chrome grants host access at the host level. Restrict delivery to our
  // exact origin and root path here and again inside the injected function.
  const tabs = await chrome.tabs.query({currentWindow: true, url: 'http://127.0.0.1/*'});
  const destination = tabs.find(tab => tab.url?.split(/[?#]/)[0] === appUrl) ||
    await chrome.tabs.create({url: appUrl, active: false});
  const payload = {type: 'immersion:youtube-transcript', videoId, cues};
  const until = Date.now() + 8000;
  while (Date.now() < until) {
    const tab = await chrome.tabs.get(destination.id);
    // A brand new tab can briefly report a complete, blank document before
    // the requested navigation commits. Wait for the expected URL too.
    if (tab.status === 'complete' && tab.url?.split(/[?#]/)[0] === appUrl) {
      const [reply] = await chrome.scripting.executeScript({
        target: {tabId: destination.id}, func: deliverTranscript, args: [payload]
      });
      if (reply?.result) {
        await chrome.tabs.update(destination.id, {active: true});
        return true;
      }
    }
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  return false;
}

async function send() {
  retryButton.hidden = true;
  statusLine.textContent = 'Reading this video’s transcript…';
  const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
  if (!/^https:\/\/(?:(?:www|m)\.)?youtube\.com\/(?:watch\?|shorts\/|live\/)/.test(tab?.url || '')) {
    throw new Error('Open a video on YouTube and click Send to Immersion there.');
  }
  let result;
  try {
    const [injection] = await chrome.scripting.executeScript({
      target: {tabId: tab.id}, func: readYouTubeTranscript
    });
    result = injection?.result;
  } catch {
    throw new Error('Chrome couldn’t read this page. Reload the video, open Show transcript, and try again.');
  }
  if (!result?.cues?.length) throw new Error(result?.error || 'Open Show transcript in the video description and try again.');
  statusLine.textContent = 'Sending ' + result.cues.length + ' lines to Immersion…';
  const accepted = await openInImmersion(result.videoId, result.cues).catch(() => false);
  if (!accepted) {
    throw new Error('Start Immersion with start.command and refresh http://127.0.0.1:8766/. Then try again from YouTube.');
  }
  window.close();
}

function run() {
  send().catch(error => {
    statusLine.textContent = error.message;
    retryButton.hidden = false;
  });
}

retryButton.addEventListener('click', run);
run();
