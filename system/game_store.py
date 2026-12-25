"""Signed, offline-first game store. No package extraction or executable hooks."""
import zlib
import hashlib
import http.client
import io
import json
import mimetypes
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = 'https://github.com/Benbentwo/arcade-games-public/releases/download/'
FEED = 'catalog-v1/catalog.json'
ROOT = Path(__file__).with_name('catalog-root.pem')
KEY_CONTEXT = b'ArcadeOS:game-key:v1\n'
CAT_CONTEXT = b'ArcadeOS:catalog:v1\n'
MAX = 64 * 1024**2
LIMIT = 131072
LEGACY = dict(id='orbital-bastion', title='Orbital Bastion', version='1.0.0',
              port=8083, size=4785583, runtime=1,
              sha256='42e0d6a76165e4ceb36370ab1274ea3794bdec2bf1bb720a1eaf7f999415c20a')
ERRORS = (zlib.error, AttributeError, ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError,
          http.client.HTTPException, RecursionError, zipfile.BadZipFile, RuntimeError)


def require(ok):
    if not ok:
        raise ValueError('Invalid game data')


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def version(game):
    return tuple(map(int, game['version'].split('.')))


def validate(doc):
    require(type(doc) is dict and set(doc) == {'revision', 'expires', 'games'})
    require(type(doc['revision']) is int and doc['revision'] > 0)
    require(type(doc['expires']) is int and doc['expires'] > 0)
    require(type(doc['games']) is list and len(doc['games']) <= 64)
    ids, ports = set(), set()
    for g in doc['games']:
        require(type(g) is dict and set(g) == set(LEGACY))
        require(re.fullmatch('[a-z0-9][a-z0-9-]{0,47}', g['id']) and g['id'] != 'star-dash')
        require(re.fullmatch(r'(0|[1-9]\d{0,5})(\.(0|[1-9]\d{0,5})){2}', g['version'], re.ASCII))
        require(re.fullmatch('[0-9a-f]{64}', g['sha256']))
        require(isinstance(g['title'], str) and 0 < len(g['title']) <= 80 and g['title'].isprintable())
        require(type(g['size']) is int and 0 < g['size'] <= MAX)
        require(type(g['port']) is int and 8083 <= g['port'] < 8147)
        require(type(g['runtime']) is int and g['runtime'] == 1)
        require((g['port'] == 8083) == (g['id'] == LEGACY['id']))
        require(g['id'] not in ids and g['port'] not in ports)
        ids.add(g['id'])
        ports.add(g['port'])
    return {g['id']: g for g in doc['games']}


def verify(key, message, signature):
    require(len(signature) == 64)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p/'key').write_bytes(key)
        (p/'data').write_bytes(message)
        (p/'sig').write_bytes(signature)
        subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',p/'key',
                        '-in',p/'data','-sigfile',p/'sig'], check=True, timeout=8,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def authenticate(raw, root):
    require(len(raw) <= LIMIT)
    env = json.loads(raw)
    require(type(env) is dict and set(env) == {'key','authorization','catalog','signature'})
    key = env['key'].encode('ascii')
    require(len(key) < 256 and key.startswith(b'-----BEGIN PUBLIC KEY-----'))
    verify(root.read_bytes(), KEY_CONTEXT + key, bytes.fromhex(env['authorization']))
    doc = env['catalog']
    verify(key, CAT_CONTEXT + encode(doc), bytes.fromhex(env['signature']))
    validate(doc)
    return doc


def successor(old, new):
    before, after = validate(old), validate(new)
    require(new == old or new['revision'] > old['revision'])
    # Keep assigned origins reserved and make versions immutable.
    for ident, g in before.items():
        n = after[ident]
        require(g['port'] == n['port'] and (version(n) > version(g) or n == g))


def package(data, game):
    require(len(data) == game['size'] and hashlib.sha256(data).hexdigest() == game['sha256'])
    z = zipfile.ZipFile(io.BytesIO(data))
    entries = z.infolist()
    require(0 < len(entries) <= 2048 and sum(x.file_size for x in entries) <= 192*1024**2)
    names = set()
    for x in entries:
        name = x.filename
        require(name == x.orig_filename and name not in names and '\\' not in name)
        require(not set(name.rstrip('/').split('/')).intersection({'', '.', '..'}))
        require(not stat.S_ISLNK(x.external_attr >> 16) and not x.flag_bits & 1)
        require(x.compress_type in (0,8) and x.file_size <= MAX)
        names.add(name)
    require(z.getinfo('index.html').file_size > 0 and z.testzip() is None)
    return z


def asset(g):
    return '{id}-v{version}/{id}-{version}.zip'.format(**g)


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        require(req.full_url.startswith(BASE) and u.scheme == 'https'
                and u.netloc == 'release-assets.githubusercontent.com')
        return urllib.request.Request(newurl)


def fetch(path, limit):
    with urllib.request.build_opener(Redirect()).open(BASE + path, timeout=30) as response:
        data = response.read(limit + 1)
        require(len(data) <= limit)
        return data


def write(path, *parts):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        tmp = Path(temp)/'new'
        with tmp.open('wb') as stream:
            for part in parts:
                stream.write(part)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)


class Store:
    def __init__(self, folder, root=ROOT, offline=False):
        self.root, self.offline = root, offline
        self.folder = folder/'games-v1'
        self.cache = self.folder/'catalog.json'
        self.legacy = folder/'orbital-bastion-1.0.0.zip'
        self.lock = threading.Lock()
        self.installed = {}
        self.servers = {}
        self.raw = b''
        self.doc = dict(revision=1, expires=1, games=[LEGACY])
        self.available = validate(self.doc)
        self.message = ''
        if self.legacy.is_file():
            try:
                package(self.legacy.read_bytes(), LEGACY)
                self.installed[LEGACY['id']] = LEGACY
            except ERRORS:
                pass
        for path in self.folder.glob('*.pack'):
            try:
                game, _ = self.read(path.stem)
                self.installed[path.stem] = game
            except ERRORS:
                self.message = 'A game needs to be downloaded again.'
        if self.cache.exists():
            try:
                self.accept(self.cache.read_bytes(), cached=True)
            except ERRORS:
                self.message = 'Saved catalog did not verify.'

    def read(self, ident):
        with (self.folder/(ident+'.pack')).open('rb') as stream:
            length = int.from_bytes(stream.read(4), 'big')
            require(0 < length <= LIMIT)
            g = validate(authenticate(stream.read(length), self.root))[ident]
            return g, package(stream.read(MAX+1), g)

    def accept(self, raw, cached=False):
        doc = authenticate(raw, self.root)
        successor(self.doc, doc)
        games = validate(doc)
        for ident, old in self.installed.items():
            g = games[ident]
            require(old['port'] == g['port'] and (g == old or version(g) > version(old)))
        if not cached:
            require(time.time() < doc['expires'] <= time.time()+366*86400)
            write(self.cache, raw)
        self.raw, self.doc, self.available = raw, doc, games

    def listing(self, refresh=False):
        with self.lock:
            if refresh and not self.offline:
                try:
                    self.accept(fetch(FEED, LIMIT))
                    self.message = 'Catalog verified.'
                except ERRORS:
                    self.message = 'Refresh failed. Showing previously verified games.'
            valid = not self.raw or self.doc['expires'] > time.time()
            return dict(message=self.message if valid else 'Catalog expired. Installed games still work.',
                        games=[dict(**g, installed=self.installed.get(i,{}).get('version'),
                                    enabled=valid and (bool(self.raw) or g == LEGACY))
                               for i,g in self.available.items()],
                        library=list(self.installed.values()))

    def install(self, ident, wanted):
        with self.lock:
            g = self.available[ident]
            require(wanted == g['version'] and self.installed.get(ident) != g)
            if self.raw:
                require(self.doc['expires'] > time.time())
            data = fetch(asset(g), g['size'])
            z = package(data, g)
            if self.raw:
                require(self.doc['expires'] > time.time())
                write(self.folder/(ident+'.pack'), len(self.raw).to_bytes(4,'big'), self.raw, data)
            else:
                require(g == LEGACY)
                write(self.legacy, data)
            self.installed[ident] = g
            if ident in self.servers:
                self.servers[ident].archive = z

    def launch(self, ident):
        with self.lock:
            g = self.installed[ident]
            if ident not in self.servers:
                if g == LEGACY and not (self.folder/(ident+'.pack')).exists():
                    z = package(self.legacy.read_bytes(), g)
                else:
                    actual, z = self.read(ident)
                    require(actual == g)
                for server in self.servers.values():
                    server.shutdown()
                    server.server_close()
                self.servers.clear()
                server = ThreadingHTTPServer(('127.0.0.1', g['port']), Handler)
                server.archive = z
                threading.Thread(target=server.serve_forever, daemon=True).start()
                self.servers[ident] = server
            return dict(port=g['port'])
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            return self.send_error(404)
        name = urllib.parse.urlsplit(self.path).path[1:] or 'index.html'
        try:
            data = self.server.archive.read(urllib.parse.unquote(name))
        except KeyError:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; worker-src 'none'; form-action 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; frame-ancestors http://127.0.0.1:8080")
        self.end_headers()
        self.wfile.write(data)
