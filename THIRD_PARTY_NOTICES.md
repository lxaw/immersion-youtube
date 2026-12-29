# Third-party notices

## CC-CEDICT

Community maintained free Chinese–English dictionary, published by MDBG.

- Project: https://cc-cedict.org/
- Publisher and download: https://www.mdbg.net/chinese/dictionary?page=cc-cedict
- License: Creative Commons Attribution-ShareAlike 4.0 International, https://creativecommons.org/licenses/by-sa/4.0/
- Referenced work: CEDICT, Copyright (C) 1997, 1998 Paul Andrew Denisowski.

The dictionary source is downloaded unmodified and retains its license and attribution header. Its definitions are displayed in the app and can be included in exported study cards. Redistributed dictionary content remains subject to CC BY-SA 4.0, including attribution and applicable ShareAlike requirements. The app’s license does not replace the dictionary’s license.

## Runtime dependencies

- youtube-transcript-api — MIT: https://github.com/jdepoix/youtube-transcript-api
- jieba — MIT: https://github.com/fxsjy/jieba
- pypinyin — MIT: https://github.com/mozillazg/python-pinyin
- Playwright (browser version and tests) — Apache-2.0, https://github.com/microsoft/playwright-python
- sherpa-onnx — Apache-2.0, https://github.com/k2-fsa/sherpa-onnx
- NumPy — BSD-3-Clause, https://numpy.org/
- certifi — MPL-2.0, https://github.com/certifi/python-certifi
- SenseVoiceSmall by FunAudioLLM — [project](https://github.com/FunAudioLLM/SenseVoice) and [model license](https://huggingface.co/FunAudioLLM/SenseVoiceSmall). The launcher downloads the quantized 2024-07-17 release from sherpa-onnx. Model weights retain their own terms.

- Python — [PSF License](https://docs.python.org/3/license.html)
- PyInstaller — [GPL with bootloader exception](https://pyinstaller.org/en/stable/license.html)
- imageio-ffmpeg — [BSD-2-Clause](https://github.com/imageio/imageio-ffmpeg)
- FFmpeg 9.0 is invoked as a separate executable for local files. The Apple Silicon build supplied by imageio-ffmpeg 0.8.2 is configured with `--enable-gpl` and includes x264 and x265, so it is distributed under the GNU GPL version 2 or later. The license text is in [licenses/GPL-2.0.txt](licenses/GPL-2.0.txt) and in the app. See the [FFmpeg source](https://ffmpeg.org/releases/ffmpeg-9.0.tar.xz) and the [imageio-ffmpeg builds](https://github.com/imageio/imageio-ffmpeg). Run the bundled executable with `-version` for its full configuration.

## Offline translation

The English–Chinese and Chinese–English packages are [Argos Translate](https://github.com/argosopentech/argospm-index) version 1.9 conversions of OPUS-MT models. The original models are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The app bundles the translation weights, vocabulary and SentencePiece model, retaining each package's README. The translation runtime uses [CTranslate2](https://github.com/OpenNMT/CTranslate2) (MIT), [SentencePiece](https://github.com/google/sentencepiece) (Apache 2.0) and [OpenCC for Python](https://github.com/yichen0831/opencc-python) (Apache 2.0).

Jörg Tiedemann and Santhosh Thottingal, “OPUS-MT — Building open translation services for the World,” Proceedings of the 22nd Annual Conference of the European Association for Machine Translation, Lisbon, 2020.

## System components

The Mac app uses macOS system fonts, AppKit, WebKit and Vision.

## Design reference

The study workflow and tone palette follow [VLC-Anki](https://github.com/lxaw/vlc-anki/blob/b1fc7db/Sources/Anki/AnkiNoteType.swift).
