#!/usr/bin/python3
"""Loopback-only trusted launcher and bundled game. No generic command API."""
import json,os,secrets,subprocess,threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import display,settings_api,game_store
ROOT=Path(os.environ.get('ARCADE_ROOT','/opt/arcade'))
CONFIG=display.CONFIG
HOST='127.0.0.1';ORIGIN=f'http://{HOST}:8080';TOKEN=secrets.token_urlsafe(32)
PREVIEW=display.Preview()
TEST=os.environ.get('ARCADE_TEST_MODE')=='1'
store=game_store.Store(CONFIG, offline=TEST)
CPU_LOCK=threading.Lock();LAST={}
def diagnostics():
    global LAST
    result={'cpu':None,'cores':[],'ram':None,'temp':None,'throttle':None,'display':None}
    try:
        with CPU_LOCK:
            for line in Path('/proc/stat').read_text().splitlines():
                name,*values=line.split()
                if not name.startswith('cpu'):break
                v=[int(x) for x in values[:8]]
                total=sum(v);idle=v[3]+v[4];old=LAST.get(name)
                usage=round(100*(1-(idle-old[1])/(total-old[0]))) if old and total>old[0] else None
                if name=='cpu':result['cpu']=usage
                else:result['cores'].append(usage)
                LAST[name]=(total,idle)
        mem={l.split(':')[0]:int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines()}
        result['ram']=round(100*(1-mem['MemAvailable']/mem['MemTotal']))
    except (OSError,ValueError,KeyError,ZeroDivisionError):pass
    try:result['temp']=round(int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000,1)
    except (OSError,ValueError):pass
    try:result['throttle']=subprocess.check_output(['vcgencmd','get_throttled'],timeout=2,text=True).strip().replace('throttled=','')
    except (OSError,subprocess.SubprocessError):pass
    result['display']=display.state()['current'];return result
class LocalHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        super().end_headers()
    def list_directory(self,path):self.send_error(403)
    def do_GET(self):
        if self.path=='/favicon.ico':self.send_response(204);self.end_headers()
        else:super().do_GET()
class LauncherHandler(LocalHandler):
    def end_headers(self):
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        super().end_headers()
    def json(self,data):
        b=json.dumps(data,separators=(',',':')).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def valid_host(self):return self.headers.get('Host')==f'{HOST}:8080' and self.headers.get('Sec-Fetch-Site') in ('same-origin',None) and self.headers.get('Origin') in (ORIGIN,None)
    def do_GET(self):
        if self.path.startswith('/api/'):
            if not self.valid_host():self.send_error(403);return
            calls={'/api/library':store.listing,'/api/health':settings_api.health,'/api/update':lambda:settings_api.status(TEST),'/api/session':lambda:{'token':TOKEN},'/api/display':display.state,'/api/diagnostics':diagnostics,'/api/catalog':lambda:store.listing(True)}
            if self.path not in calls:self.send_error(404);return
            self.json(calls[self.path]());return
        super().do_GET()
    def do_POST(self):
        if not self.valid_host() or self.headers.get('Origin')!=ORIGIN or not secrets.compare_digest(self.headers.get('X-Arcade-Token',''),TOKEN):self.send_error(403);return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if self.headers.get('Content-Type')!='application/json' or not 0<n<=1024:raise ValueError()
            d=json.loads(self.rfile.read(n))
            if not isinstance(d,dict):raise ValueError()
            if self.path in ('/api/game-install','/api/game-launch'):
                try:
                    if self.path=='/api/game-launch':
                        self.json(store.launch(d['id']))
                    else:
                        store.install(d['id'],d['version'])
                        self.json(store.listing())
                except game_store.ERRORS:
                    self.send_error(503)
                return
            elif self.path=='/api/heartbeat':
                if d:raise ValueError()
                settings_api.heartbeat()
            elif self.path=='/api/update':
                settings_api.update(d,TEST)
            elif self.path=='/api/wifi':
                self.json(settings_api.wifi(d,TEST));return
            elif self.path=='/api/power':
                command={'restart':'reboot','shutdown':'poweroff'}[d['action']]
                if not TEST:subprocess.run(['/usr/bin/systemctl','--no-wall',command],capture_output=True,timeout=10,check=True)
            elif self.path=='/api/display':
                if d['mode'] not in display.PRESETS:raise ValueError()
                if not TEST:PREVIEW.begin(d['mode'])
            elif self.path=='/api/display-confirm':
                if not TEST:PREVIEW.confirm()
            elif self.path=='/api/display-revert':
                if not TEST:PREVIEW.revert()
            else:self.send_error(404);return
        except (ValueError,KeyError,TypeError):self.send_error(400);return
        except (OSError,subprocess.SubprocessError):self.send_error(503);return
        self.send_response(204);self.end_headers()
def main():
    benchmark=ThreadingHTTPServer((HOST,8082),partial(LocalHandler,directory=str(ROOT/'games/star-dash')))
    threading.Thread(target=benchmark.serve_forever,daemon=True).start()
    launcher=ThreadingHTTPServer((HOST,8080),partial(LauncherHandler,directory=str(ROOT/'launcher')))
    try:launcher.serve_forever()
    finally:benchmark.shutdown();benchmark.server_close();launcher.server_close()
if __name__=='__main__':main()
