// Self-contained so Chrome can inject this function into the active tab.
async function readYouTubeTranscript(options = {}) {
  function currentVideo() {
    const url = new URL(location.href);
    if (url.protocol !== 'https:' || !['www.youtube.com', 'youtube.com', 'm.youtube.com'].includes(url.hostname)) return '';
    const id = url.pathname === '/watch' ? url.searchParams.get('v') :
      url.pathname.match(/^\/(?:live|shorts)\/([\w-]{11})\/?$/)?.[1];
    return /^[\w-]{11}$/.test(id || '') ? id : '';
  }
  const videoId = currentVideo();
  const fail = error => ({videoId, cues: [], error});
  if (!videoId) return fail('Open a video on YouTube, then try again.');

  const rows = [
    'ytd-transcript-segment-renderer', 'transcript-segment-view-model',
    'yt-transcript-segment-view-model', '[class*="TranscriptSegmentViewModelHost"]'
  ].join(',');
  const panel = [
    'ytd-transcript-segment-list-renderer', 'ytd-transcript-renderer',
    'ytd-engagement-panel-section-list-renderer[target-id*="transcript"]',
    'ytd-engagement-panel-section-list-renderer[panel-identifier*="transcript"]'
  ].join(',');
  const visible = node => node && !node.closest('[hidden],[visibility="ENGAGEMENT_PANEL_VISIBILITY_HIDDEN"]') &&
    node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden';
  const clean = value => (value || '').replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, '').replace(/\s+/g, ' ').trim();
  function timestamp(value) {
    const stamp = clean(value).normalize('NFKC')
      .replace(/[٠-٩۰-۹]/g, digit => String(digit.charCodeAt(0) & 15));
    if (!/^(?:\d{1,3}:[0-5]\d|\d{1,4}):[0-5]\d$/.test(stamp)) return null;
    return stamp.split(':').reduce((total, part) => total * 60 + Number(part), 0);
  }
  function readRows() {
    let segments = [...document.querySelectorAll(rows)];
    if (!segments.length) {
      // Some layouts have a button per segment without a custom element.
      segments = [...document.querySelectorAll(':is(' + panel + ') :is([role="button"],button,.segment)')];
    }
    const byStart = new Map();
    for (const row of segments) {
      if (!visible(row)) continue;
      const timeNode = row.querySelector('.segment-timestamp,[class*="TranscriptSegmentViewModelTimestamp"]') ||
        [...row.querySelectorAll('span,div,yt-formatted-string')].find(n => timestamp(n.textContent) !== null);
      const line = clean(row.innerText || row.textContent);
      const stamp = clean(timeNode?.textContent) || line.split(' ')[0];
      const start = timestamp(stamp);
      if (start === null) continue;
      const textNode = row.querySelector('.segment-text,[class*="TranscriptSegmentViewModelText"]');
      const text = clean(textNode?.textContent || (line.startsWith(stamp) && line.slice(stamp.length)));
      if (!text) continue;
      // YouTube prints whole seconds, occasionally shared by adjacent rows.
      if (!byStart.has(start)) byStart.set(start, new Set());
      byStart.get(start).add(text);
    }
    const starts = [...byStart.keys()].sort((a, b) => a - b);
    return starts.map((start, i) => ({
      start, end: Math.min(starts[i + 1] ?? start + 5, start + 10),
      text: [...byStart.get(start)].join(' '), translation: ''
    }));
  }

  function showTranscriptButton() {
    const sectionButtons = document.querySelectorAll(
      'ytd-video-description-transcript-section-renderer button, ' +
      'ytd-video-description-transcript-section-renderer [role="button"], ' +
      'button[aria-label="Show transcript" i]'
    );
    const button = [...sectionButtons].find(visible);
    if (button) return button;
    const alternatives = document.querySelectorAll(
      'ytd-watch-metadata button, #description button, #description [role="button"]'
    );
    return [...alternatives].find(node => visible(node) &&
      /^(show transcript|显示文字稿|顯示文字稿|显示转录文本|顯示轉錄稿|文字起こしを表示)$/i.test(
        clean(node.getAttribute('aria-label') || node.textContent)));
  }

  const until = performance.now() + (options?.timeoutMs ?? 9000);
  let expanded = false, opened = false, lastCount = 0;
  do {
    if (videoId !== currentVideo()) return fail('The video changed. Try again on the new video.');
    const cues = readRows();
    if (cues.length) {
      // Give YouTube a second render pass to finish populating the transcript.
      if (lastCount === cues.length || performance.now() + 200 >= until) return {videoId, cues, error: ''};
      lastCount = cues.length;
    } else if (!opened && ![...document.querySelectorAll(panel)].some(visible)) {
      const show = showTranscriptButton();
      if (show) {
        show.click();
        opened = true;
      } else if (!expanded) {
        const more = document.querySelector('#description-inline-expander #expand, ytd-watch-metadata #description #expand');
        if (visible(more)) {
          more.click();
          expanded = true;
        }
      }
    }
    await new Promise(resolve => setTimeout(resolve, 200));
  } while (performance.now() < until);
  return fail('Open Show transcript in the video description, turn on timestamps, and try again. Some videos have no transcript.');
}
