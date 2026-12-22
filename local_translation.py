"""On-demand English ↔ Mandarin translation. Only --setup uses the network."""
import argparse
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import zipfile

DATA = Path(__file__).resolve().parent / 'data' / 'translation'
MODELS = {
    'zh_en': '62e7af5a3a48b530e47b7b3e5c78c2de79073ecd815750d2bf3ab35b4a67da2d',
    'en_zh': '433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab',
}
FILES = ('sentencepiece.model', 'model/config.json', 'model/model.bin',
         'model/shared_vocabulary.json', 'README.md', 'metadata.json')
LOCK = threading.Lock()


def install(pair, archive):
    with open(archive, 'rb') as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != MODELS[pair]:
        raise ValueError('Unexpected translation model. Check the Argos package version.')
    target = DATA / pair
    with zipfile.ZipFile(archive) as package:
        for filename in FILES:
            dest = target / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(package.read(f'translate-{pair}-1_9/{filename}'))


def setup():
    for pair in MODELS:
        if all((DATA / pair / file).is_file() for file in FILES):
            continue
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / 'model.zip'
            url = f'https://argos-net.com/v1/translate-{pair}-1_9.argosmodel'
            subprocess.run(['curl', '--fail', '--location', '--retry', '2', url, '-o', archive], check=True)
            install(pair, archive)


@lru_cache(maxsize=2)
def _engine(pair):
    from ctranslate2 import Translator
    from sentencepiece import SentencePieceProcessor
    from opencc import OpenCC
    path = DATA / pair
    engine = Translator(str(path / 'model'), device='cpu', compute_type='default',
                        intra_threads=2, inter_threads=1)
    sp = SentencePieceProcessor(model_file=str(path / 'sentencepiece.model'))
    return engine, sp, OpenCC('t2s') if pair == 'zh_en' else None


@lru_cache(maxsize=512)
def _translate(text, pair):
    engine, sp, simplify = _engine(pair)
    if simplify:
        text = simplify.convert(text)
    # Split long cues at punctuation or word boundaries. Do not let the
    # model silently truncate the end of a pasted transcript.
    chunks = []
    while len(text) > 180:
        breaks = list(re.finditer(r'[。！？；.!?]\s*|[,，]\s*|\s+', text[:180]))
        end = breaks[-1].end() if breaks and breaks[-1].end() > 80 else 180
        chunks.append(text[:end])
        text = text[end:]
    chunks.append(text)
    inputs = [sp.encode(chunk, out_type=str) for chunk in chunks if chunk.strip()]
    results = engine.translate_batch(inputs, beam_size=4, max_batch_size=4,
                                     max_input_length=0, max_decoding_length=320,
                                     replace_unknowns=True)
    # OPUS-MT uses a shared vocabulary with target pieces that can be absent
    # from the source SentencePiece model.
    segments = [''.join(row.hypotheses[0]).replace('▁', ' ').strip() for row in results]
    output = (' ' if simplify else '').join(segments)
    if not simplify:
        output = re.sub(r'(?<=[\u3400-\u9fff，。？！]) +(?=[\u3400-\u9fff，。？！])', '', output)
    if not output:
        raise RuntimeError('No translation was produced.')
    return output


def translate(text, source, target):
    if not isinstance(text, str) or not text.strip() or len(text) > 5000:
        raise ValueError('Choose a subtitle line with up to 5,000 characters.')
    if (source, target) not in [('zh', 'en'), ('en', 'zh')]:
        raise ValueError('Choose English or Mandarin as the translation language.')
    with LOCK:
        return _translate(' '.join(text.split()), f'{source}_{target}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup', action='store_true')
    if parser.parse_args().setup:
        setup()
