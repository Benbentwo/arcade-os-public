#!/usr/bin/env python3
"""Stage a human-reviewed, prebuilt static game; never executes or publishes it."""
import argparse, hashlib, json, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MARKER='<!-- ARCADE_ADAPTER -->'
INJECT='<script src="arcade-input.js"></script><script src="arcade-bridge.js"></script>'
def prepare(source, output):
    source=source.resolve(); output=output.resolve()
    if not source.is_dir() or output.exists() or source in output.parents: raise ValueError('Use a reviewed source and a new output directory outside it')
    files=list(source.rglob('*'))
    if len(files)>3000 or any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in files): raise ValueError('Unsafe game tree')
    if sum(p.stat().st_size for p in files if p.is_file())>200*1024*1024: raise ValueError('Game exceeds 200 MiB')
    html=(source/'index.html').read_text()
    if html.count(MARKER)!=1 or '<script' in html.split(MARKER)[0].lower(): raise ValueError('Place one ARCADE_ADAPTER marker before game scripts')
    if any((source/n).exists() for n in ('arcade-input.js','arcade-bridge.js','arcade-integrity.json')): raise ValueError('Reserved adapter filename')
    shutil.copytree(source,output)
    (output/'index.html').write_text(html.replace(MARKER,INJECT))
    for src,dst in [('input.js','arcade-input.js'),('game-bridge.js','arcade-bridge.js')]:shutil.copyfile(ROOT/'launcher'/src,output/dst)
    hashes={p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.rglob('*')) if p.is_file()}
    (output/'arcade-integrity.json').write_text(json.dumps(hashes,indent=2)+'\n')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('output',type=Path);a=parser.parse_args();prepare(a.source,a.output)
