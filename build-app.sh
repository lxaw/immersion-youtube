#!/bin/zsh
# Build a self-contained, locally signed app using a private staging directory.
set -euo pipefail
cd "${0:A:h}"
python=.venv/bin/python
if [[ ! -x "$python" ]]; then
  "${PYTHON:-python3}" -m venv .venv
fi
if ! "$python" -c 'import PyInstaller, jieba, pypinyin, youtube_transcript_api, imageio_ffmpeg, numpy, sherpa_onnx, ctranslate2, sentencepiece, opencc' 2>/dev/null; then
  "$python" -m pip install -r requirements-build.txt
fi
"$python" local_asr.py --setup
"$python" local_translation.py --setup
if [[ ! -s data/cedict_ts.u8 ]]; then
  curl --fail --location --retry 2 'https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz' -o data/cedict.gz
  "$python" -c 'import gzip, pathlib; pathlib.Path("data/cedict_ts.u8").write_bytes(gzip.open("data/cedict.gz", "rb").read())'
fi
work=$(mktemp -d "${TMPDIR:-/private/tmp}/immersion-build.XXXXXXXX")
print "Building in $work"
trap '/usr/bin/find "$work" -depth -delete' EXIT
for helper in ocr:read-subtitles WebKitReader:immersion-reader; do
  swiftc -O -target "$(uname -m)-apple-macosx13.0" \
    -module-cache-path "${TMPDIR:-/private/tmp}/immersion-native-swift-cache" \
    "${helper%:*}.swift" -o "$work/${helper#*:}"
done
export PYINSTALLER_CONFIG_DIR="$work/config"
ffmpeg=$("$python" -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')
"$python" -m PyInstaller --noconfirm --name immersion-server --onedir \
  --distpath "$work/dist" --workpath "$work/build" --specpath "$work" \
  --collect-data jieba --collect-data pypinyin --collect-binaries sherpa_onnx \
  --collect-data opencc --collect-binaries ctranslate2 --add-data "$PWD/data/translation:data/translation" \
  --hidden-import imageio_ffmpeg.binaries --copy-metadata youtube-transcript-api \
  --exclude-module playwright --exclude-module tkinter \
  --add-data "$PWD/static:static" --add-data "$PWD/data/cedict_ts.u8:data" \
  --add-data "$PWD/data/asr/model.int8.onnx:data/asr" --add-data "$PWD/data/asr/tokens.txt:data/asr" \
  --add-data "$PWD/LICENSE:." --add-data "$PWD/THIRD_PARTY_NOTICES.md:." --add-data "$PWD/licenses:licenses" \
  --add-binary "$ffmpeg:imageio_ffmpeg/binaries" \
  --add-binary "$work/read-subtitles:data/ocr" \
  --add-binary "$work/immersion-reader:data/ocr" server.py
./mac/build.sh "$work/dist/immersion-server" "${1:-$HOME/Desktop/Immersion.app}"
