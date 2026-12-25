import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'tools'))
import catalog as c
import game_store as g


def fixture(folder):
    c.HOME = folder
    c.KEY = folder/'games-private.pem'
    c.ROOT = folder/'os.pub'
    c.OUT = folder/'catalog.json'
    c.AUTH = folder/'auth.json'
    for key in [c.KEY, folder/'private.pem']:
        subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',key],check=True)
    subprocess.run(['openssl','pkey','-in',folder/'private.pem','-pubout','-out',c.ROOT],check=True)
    c.init()


def game(ver, name='index.html'):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr(name, 'game '+ver)
    data=b.getvalue()
    return dict(id='sample',title='Sample',port=8084,version=ver,runtime=1,
                size=len(data),sha256=hashlib.sha256(data).hexdigest()),data


class TestCatalog(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name)
        fixture(self.dir)
        self.folder=self.dir/'config'
        self.store=g.Store(self.folder,c.ROOT)

    def test_trust(self):
        raw=c.OUT.read_bytes()
        self.store.accept(raw)
        for field in ['authorization','signature','key','catalog']:
            doc=json.loads(raw)
            if field=='catalog':
                doc[field]['revision']+=1
            else:
                doc[field]='00'
            with self.assertRaises(g.ERRORS):
                self.store.accept(g.encode(doc))
        c.issue(dict(revision=3,games=[g.LEGACY]))
        self.store.accept(c.OUT.read_bytes())
        with self.assertRaises(ValueError):
            self.store.accept(raw)
        self.assertEqual(self.store.doc['revision'],3)

    def test_independent(self):
        item,data=game('1.0.0')
        c.issue(dict(revision=3,games=[g.LEGACY,item]))
        self.store.accept(c.OUT.read_bytes())
        with patch.object(g,'fetch',return_value=data):
            self.store.install('sample','1.0.0')
        new,other=game('1.1.0')
        c.issue(dict(revision=4,games=[g.LEGACY,new]))
        self.store.accept(c.OUT.read_bytes())
        for bad in (data,other[:-1],other+b'x'):
            with patch.object(g,'fetch',return_value=bad),self.assertRaises(ValueError):
                self.store.install('sample','1.1.0')
        with patch.object(g,'fetch',return_value=other),patch.object(Path,'replace',side_effect=OSError),self.assertRaises(OSError):
            self.store.install('sample','1.1.0')
        self.assertEqual(self.store.read('sample')[0],item)
        with patch.object(g,'fetch',return_value=other):
            self.store.install('sample','1.1.0')
        with self.assertRaises(ValueError):
            c.issue(dict(revision=5,games=[g.LEGACY,item]))
        with patch.object(time,'time',return_value=time.time()+200*86400):
            offline=g.Store(self.folder,c.ROOT,offline=True)
            self.assertFalse(offline.listing()['games'][1]['enabled'])
            self.assertEqual(offline.read('sample')[0],new)
            self.assertEqual(offline.launch('sample')['port'],8084)
            server=offline.servers['sample']
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8084/') as r:
                self.assertEqual(r.read(),b'game 1.1.0')

    def test_constraints(self):
        item,data=game('1.0.0','../index.html')
        with self.assertRaises(ValueError):
            g.package(data,item)
        for change in [dict(id='../escape'),dict(port=8083),dict(version='latest'),dict(runtime=2)]:
            with self.assertRaises(ValueError):
                c.issue(dict(revision=3,games=[g.LEGACY,{**item,**change}]))


if __name__=='__main__':
    unittest.main()
