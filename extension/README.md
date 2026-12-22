# Send to Immersion

Use this Chrome extension when a video has a transcript on YouTube and automatic loading in Immersion fails.

1. Start Immersion using `start.command`. Its default address is [http://127.0.0.1:8766/](http://127.0.0.1:8766/).
2. In Chrome, open `chrome://extensions`, turn on **Developer mode**, and click **Load unpacked**. Choose this `extension` folder, which contains `manifest.json`. You only need to do this once.
3. Open a video on YouTube. To choose a specific language, expand the description, click **Show transcript**, then pick the language in the transcript panel and keep timestamps visible.
4. Use Chrome’s Extensions menu to click **Send to Immersion**. Leave the popup open while it reads the lines. It can open the transcript panel for you. When Immersion accepts the lines, Chrome switches to the local app.

If you updated the files, use the reload button for the extension in `chrome://extensions` and refresh Immersion. If the player has no **Show transcript** option or the panel looks different, use Immersion's subtitle import controls.

YouTube displays start times rounded to seconds. Lines with the same timestamp are combined. Each line ends at the next timestamp or after ten seconds, whichever comes first. The last line stays visible for five seconds.

The extension uses Chrome’s `activeTab` and `scripting` permissions to read the YouTube page when you click the extension. Its only persistent host permission is HTTP access to the loopback address `127.0.0.1`. Chrome grants that permission across ports. The code checks the exact app address and sends the video ID and transcript lines to the local page via `window.postMessage`. It has no background worker or storage and makes no direct requests to a transcript service.
