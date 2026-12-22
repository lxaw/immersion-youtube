#!/bin/zsh
set -e
cd "${0:A:h}"
if curl -fsS --max-time 2 'http://127.0.0.1:8766/api/health' 2>/dev/null | /usr/bin/grep -q '"captionReader": true'; then
  open http://127.0.0.1:8766
  exit 0
fi
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import jieba,pypinyin,youtube_transcript_api,playwright.sync_api,ctranslate2,sentencepiece,opencc' 2>/dev/null; then
  .venv/bin/python -m pip install -q -r requirements.txt
fi
.venv/bin/python local_translation.py --setup || echo "Local translation setup failed. Existing subtitle translations are still available."
if ! .venv/bin/python -c 'import local_asr,sys; sys.exit(not local_asr.available())'; then
  echo "Setting up local Mandarin speech recognition…"
  if .venv/bin/python -m pip install -q -r requirements-asr.txt; then
    .venv/bin/python local_asr.py --setup || echo "Speech setup failed. On-screen text recognition is still available."
  fi
fi
if [[ ! -s data/cedict_ts.u8 ]]; then
  echo "Downloading the CC-CEDICT Mandarin dictionary…"
  mkdir -p data
  curl --fail --location --retry 2 'https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz' -o data/cedict.gz
  .venv/bin/python -c 'import gzip, pathlib; pathlib.Path("data/cedict_ts.u8").write_bytes(gzip.open("data/cedict.gz", "rb").read())'
fi
(sleep 1; open http://127.0.0.1:8766) &
exec .venv/bin/python server.py
