"""Read the timestamped plain text copied from YouTube's transcript panel."""

import re


# YouTube rounds displayed times to whole seconds. Accept either a dedicated
# timestamp line or a timestamp beside the caption, including bracketed copies.
_TIME = re.compile(
    r"^[\[(（【]?(?:(\d{1,3})[:：]([0-5]\d)|(\d{1,4}))[:：]([0-5]\d)"
    r"(?![\d:]|：\d|[.,]\d)[\])）】]?\s*(.*)$"
)
_PANEL_TEXT = re.compile(
    r"Transcript|Search in video|Toggle timestamps|Show transcript|Hide transcript|"
    r"视频转录稿|显示转录稿|在视频中搜索|切换时间戳|查看轉錄稿|在影片中搜尋|切換時間戳|"
    r"(?:Chinese(?: \((?:Simplified|Traditional)\))?|Mandarin|English|"
    r"中文(?:[（(][简簡繁][体體][）)])?|[简簡繁][体體]中文|英语|英語)"
    r"(?:\s*[（(](?:auto-generated|自动生成|自動產生|自動生成)[）)])?",
    re.IGNORECASE,
)


def parse_transcript_text(content):
    """Return timed cues, or an empty list when the copy has no timed speech."""
    if not isinstance(content, str):
        raise ValueError("Paste the transcript as plain text.")

    # Different lines may share a displayed second. Keep all of their text in
    # one seekable cue instead of creating zero-duration or overlapping cues.
    groups = {}
    current = None
    for raw in content.splitlines():
        line = raw.strip(" \t\u00a0\ufeff\u200b\u200e\u200f").strip()
        if not line:
            continue
        match = _TIME.match(line)
        if match:
            hours, minutes, total_minutes, seconds, line = match.groups()
            start = int(hours or 0) * 3600 + int(minutes or total_minutes) * 60 + int(seconds)
            current = groups.setdefault(start, [])
        elif current and _PANEL_TEXT.fullmatch(line):
            # A language name can itself be the speech after a timestamp.
            continue
        if current is not None and line:
            current.append(line)

    # Copies provide starts only. Avoid leaving speech on screen through
    # long silences and give the last line a short, finite replay interval.
    starts = sorted(start for start, lines in groups.items() if lines)
    cues = []
    for index, start in enumerate(starts):
        end = min(starts[index + 1], start + 10) if index + 1 < len(starts) else start + 5
        text = " ".join(groups[start])
        if len(text) > 5000:
            raise ValueError("A subtitle exceeds 5,000 characters. Copy with timestamps visible.")
        cues.append({"start": start, "end": end, "text": text, "translation": ""})
    return cues
