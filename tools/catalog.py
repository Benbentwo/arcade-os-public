"""Local game catalog signer. Requires Python 3.11+ and OpenSSL 3."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO/'system'))
import game_store as gs

ROOT = REPO/'image-builder/ota-public.pem'
HOME = Path.home()/'.arcade-signing'
KEY = HOME/'games-private.pem'
AUTH = HOME/'games-authorization.json'
OUT = HOME/'catalog.json'
REMOTE = 'Benbentwo/arcade-games-public'


def sign(key, data):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'message'
        path.write_bytes(data)
        return subprocess.check_output(['openssl','pkeyutl','-sign','-rawin','-inkey',key,'-in',path])


def init():
    HOME.mkdir(mode=0o700, exist_ok=True)
    if not AUTH.exists():
        if not KEY.exists():
            print('Choose a new game key passphrase and confirm it.', flush=True)
            with tempfile.TemporaryDirectory(dir=HOME) as tmp:
                path = Path(tmp)/'new.pem'
                subprocess.run(['openssl','genpkey','-algorithm','ED25519','-aes-256-cbc','-out',path],check=True)
                path.chmod(0o600)
                KEY.hardlink_to(path)
        print('Unlock the game key to export its public half.', flush=True)
        pub = subprocess.check_output(['openssl','pkey','-in',KEY,'-pubout'])
        gs.require(pub != ROOT.read_bytes() and len(pub) == 113)
        print('Unlock the OS key to authorize this public game key once.', flush=True)
        sig = sign(HOME/'private.pem', gs.KEY_CONTEXT+pub)
        gs.verify(ROOT.read_bytes(), gs.KEY_CONTEXT+pub, sig)
        gs.write(AUTH, gs.encode(dict(key=pub.decode(),authorization=sig.hex())))
    if not OUT.exists():
        issue(dict(revision=2,games=[gs.LEGACY]))
    else:
        gs.authenticate(OUT.read_bytes(), ROOT)
        print('Existing catalog preserved:', OUT)


def issue(doc):
    doc['expires'] = int(time.time()) + 180*86400
    gs.validate(doc)
    if OUT.exists():
        gs.successor(gs.authenticate(OUT.read_bytes(),ROOT),doc)
    env = json.loads(AUTH.read_bytes())
    print('Unlock the game key to sign revision', doc['revision'], flush=True)
    env.update(catalog=doc,signature=sign(KEY, gs.CAT_CONTEXT+gs.encode(doc)).hex())
    data = gs.encode(env)
    gs.authenticate(data, ROOT)
    gs.write(OUT, data)
    print('Verified', OUT, 'Nothing uploaded.')


def publish():
    data = OUT.read_bytes()
    doc = gs.authenticate(data,ROOT)
    gs.require(doc['expires'] > time.time())
    # Verify each hosted asset before pointing clients at it.
    for g in doc['games']:
        gs.package(gs.fetch(gs.asset(g),g['size']),g)
    gh = ['gh','release']
    tags = json.loads(subprocess.check_output(gh+['list','-R',REMOTE,'--limit','1000','--json','tagName']))
    if any(x['tagName']=='catalog-v1' for x in tags):
        old = gs.authenticate(gs.fetch(gs.FEED,gs.LIMIT),ROOT)
        gs.successor(old,doc)
        if old != doc:
            subprocess.run(gh+['upload','catalog-v1',OUT,'-R',REMOTE,'--clobber'],check=True)
    else:
        subprocess.run(gh+['create','catalog-v1',OUT,'-R',REMOTE,'--title','Signed game catalog',
                           '--notes','Arcade OS runtime 1','--latest=false'],check=True)
    gs.require(gs.authenticate(gs.fetch(gs.FEED,gs.LIMIT),ROOT) == doc)
    print('Verified live catalog revision',doc['revision'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    for cmd in ('init','renew','publish'):
        commands.add_parser(cmd)
    add=commands.add_parser('add')
    add.add_argument('id')
    add.add_argument('version')
    add.add_argument('title')
    add.add_argument('zip',type=Path)
    args=parser.parse_args()
    if args.action=='init':
        return init()
    if args.action=='publish':
        return publish()
    doc=gs.authenticate(OUT.read_bytes(),ROOT)
    if args.action=='add':
        games=gs.validate(doc)
        old=games.get(args.id)
        gs.require(args.zip.stat().st_size <= gs.MAX)
        data=args.zip.read_bytes()
        g=dict(id=args.id,version=args.version,title=args.title,runtime=1,
               port=old['port'] if old else 8083+len(games),
               size=len(data),sha256=hashlib.sha256(data).hexdigest())
        games[args.id]=g
        doc['games']=list(games.values())
        gs.validate(doc)
        gs.package(data,g)
        gs.require(args.zip.name==gs.asset(g).split('/')[1])
        print('Required GitHub release asset:',gs.asset(g))
    doc['revision']+=1
    issue(doc)


if __name__=='__main__':
    main()
