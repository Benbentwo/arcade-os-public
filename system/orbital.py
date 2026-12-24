"""A single game pinned by the OS image. Never execute catalog-provided URLs."""
import hashlib
import io
import mimetypes
import os
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path

NAME = 'orbital-bastion-1.0.0.zip'
URL = 'https://github.com/Benbentwo/arcade-games-public/releases/download/orbital-bastion-v1.0.0/' + NAME
SIZE = 4785583
SHA = '42e0d6a76165e4ceb36370ab1274ea3794bdec2bf1bb720a1eaf7f999415c20a'
lock = threading.Lock()
archive = None


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if req.full_url != URL or u.scheme != 'https' or u.netloc != 'release-assets.githubusercontent.com':
            raise OSError('Unexpected game host')
        return urllib.request.Request(newurl)


def fetch():
    with urllib.request.build_opener(Redirect()).open(URL, timeout=30) as response:
        return response.read(SIZE + 1)


def checked(data):
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError('Wrong game package')
    return zipfile.ZipFile(io.BytesIO(data))


def restore(folder):
    global archive
    try:
        with (folder / NAME).open('rb') as stream:
            archive = checked(stream.read(SIZE + 1))
    except (OSError, ValueError):
        archive = None


def install(folder):
    global archive
    with lock:
        if archive is not None:
            return
        data = fetch()
        game = checked(data)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / NAME
            with path.open('wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            path.replace(folder / NAME)
        archive = game


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') != '127.0.0.1:8083' or archive is None:
            return self.send_error(404)
        name = urllib.parse.urlsplit(self.path).path[1:] or 'index.html'
        try:
            data = archive.read(name)
        except KeyError:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors http://127.0.0.1:8080")
        self.end_headers()
        self.wfile.write(data)
