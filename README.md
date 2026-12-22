# Immersion for Mac

Double-click **Immersion.app** on the Desktop. The app has its own window, menus, video player, dictionary and local subtitle reader. YouTube playback needs an internet connection. The Mac app includes the Python runtime and local models and starts and stops its own service.

## Watch and study

1. Paste a YouTube link or video ID and press **Open**. **⌘O** focuses the link field. **History** reopens recent videos at their saved positions.
2. Click a timestamp to play a line. Click a Chinese word in either subtitle view to pause and see its pinyin, definitions and source sentence. The dictionary recognizes Traditional and Simplified Chinese.
3. **Save word** adds the entry to **Vocabulary**. The plus button beside a line saves the sentence. **Vocabulary → Export for Anki** writes all saved entries as a UTF-8 TSV. In Anki, choose **File → Import** and map the two columns to Front and Back if prompted.
4. **Save SRT** exports all timed subtitle lines, including lines hidden by the search filter. During a scan, **Save partial SRT** exports only the lines read so far. The file name includes `-partial`.

## Reading a line

Click the line background or its chevron to pause and reveal the translation. Click again to close it. The same control is available under the player. **Bilingual** keeps translations visible as you watch. English lines open in Mandarin, with clickable words and pinyin. Mandarin lines open in English. The app prefers existing translations and uses local translation models for missing ones, including subtitles imported from files. Machine translations may miss context, names or idioms.

The dark player uses the VLC Mandarin tone palette. Each character takes its color from its pronunciation in the word. **Pinyin** hides or shows the readings without changing the colors.

| Tone | Color | Example |
| --- | --- | --- |
| First | Red | 妈 mā |
| Second | Orange | 麻 má |
| Third | Green | 马 mǎ |
| Fourth | Blue | 骂 mà |
| Neutral | Normal text | 吗 ma |

Listening mode hides the app’s subtitles. Text embedded in the picture remains visible.

## Subtitle sources

A complete local scan opens immediately. For a new video, Immersion checks for creator-provided Chinese captions, then YouTube’s automatic Chinese tracks. To request the latter directly, choose **Subtitle options → Auto-generated Mandarin**. If the request fails, the current subtitles stay in place. The language menu lists available tracks and distinguishes the source. Dictionary lookup is Chinese–English.

When a track cannot be retrieved, Immersion tries the embedded player and scans the video on this Mac. This uses an additional muted video stream, independent of the visible playhead. The reader checks for Chinese text from YouTube and uses Apple Vision to read subtitles printed near the bottom of the picture. Speech recognition depends on the player supplying audio. Some WebKit streams return silence. For those, use a matching local file if you need speech recognition.

- **Stop** pauses the scan. **Full subtitles** continues from the first unread section. Keep Immersion open until the scan finishes. A completed scan covers the video timeline. Fast cuts, names, short lines and stylized text can still produce missed or incorrect characters.
- **Subtitle options → Scan from start** starts a new pass in the selected mode. **Picture only** is useful for videos with text printed in the image.
- **Subtitle options → From video or audio file…** uses a matching local recording of the open video. Select **Speech only** for Mandarin audio. FFmpeg and SenseVoice run locally. Keep the file available while the scan runs.
- **Paste a transcript** accepts timestamped text copied from YouTube’s **Show transcript** panel. Keep timestamps visible.
- **Import subtitles** (⇧⌘O) accepts UTF-8 SRT, VTT and timestamped TXT files up to 2 MB. Imported subtitles can also be studied without a video.

YouTube can limit caption requests, restrict embedding or omit a caption track. Local recognition is an estimate. It cannot access a video that YouTube refuses to play.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| Space | Play or pause |
| Left and right | Seek 5 seconds |
| `,` and `.` | Previous or next line |
| R | Replay current line |
| P | Pause after each line |
| L | Toggle listening mode |
| ? | Keyboard reference |

Click outside YouTube’s frame to give these shortcuts focus. They are disabled while you type.

## Storage

The app saves scan results in `~/Library/Application Support/Immersion/captions/`. Media frames and audio samples used by the reader are processed in memory. Pasted transcripts and imported files apply to the current session. Save an SRT to keep a copy.

Vocabulary and history use the Mac app’s WebKit storage. The optional browser version has its own storage. The app listens on the loopback interface on port 18767 and closes the service on quit. YouTube receives playback, metadata and caption requests. Dictionary lookup, pinyin and recognition run locally. Pronunciation uses system speech synthesis.

## Build and verify

The local build targets the architecture of the build Mac. Use macOS with Xcode Command Line Tools and Python 3.9 or newer. The build uses a virtual environment and downloads the Mandarin speech model, English–Chinese translation models and CC-CEDICT if missing. It signs the result locally. This build has no Apple notarization.

```sh
./build-app.sh "$HOME/Desktop/Immersion.app"
.venv/bin/python -B tests/bundle_check.py "$HOME/Desktop/Immersion.app/Contents/Resources/backend/immersion-server"
IMMERSION_TEST_VISION=1 .venv/bin/python -B -m unittest discover -s tests -p 'test_*.py' -v
.venv/bin/python tests/browser_check.py
.venv/bin/python tests/tab_reader_check.py
.venv/bin/python extension-tests/test_extension.py
```

The browser tests use Chrome, Playwright and local fixtures. The bundle check generates a temporary recording, verifies both recognition modes and checks coverage beyond one minute. For a live check, open the Mac app with a fully scanned video, then run `swift tests/webkit_check.swift 18767 VIDEO_ID` with its 11-character ID.

The optional browser version starts with `./start.command` on port 8766. It includes a tab reader for Chrome and supports the optional [Send to Immersion extension](extension/README.md). Neither is needed to use the Mac app.

## Attribution

The dictionary is [CC-CEDICT](https://cc-cedict.org/), published by [MDBG](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Its original header and attribution are retained. See [third-party notices](THIRD_PARTY_NOTICES.md).

The study workflow was inspired by [VLC-Anki](https://github.com/lxaw/vlc-anki). This independent app has no affiliation with YouTube, Google, Anki or VLC-Anki.
