"""X11 mode changes, restricted to EDID-advertised safe test presets."""
import json, os, pathlib, re, subprocess, threading
PRESETS = ('1280x720','1920x1080','3840x2160')
CONFIG=pathlib.Path(os.environ.get('ARCADE_CONFIG',pathlib.Path.home()/'.config/arcade'))
def state():
    try: out=subprocess.check_output(['xrandr','--query'],text=True,timeout=3)
    except (OSError,subprocess.SubprocessError): return {'output':None,'current':None,'modes':[]}
    output=None; current=None; modes=[]
    for line in out.splitlines():
        if not line.startswith(' '):
            if output: break
            m=re.match(r'^(\S+) connected(?: primary)?(?: (\d+x\d+)\+\d+\+\d+)?',line)
            if m and m.group(2): output,current=m.groups()
        elif output:
            m=re.match(r'^\s+(\d+x\d+)\s',line)
            if m and m.group(1) in PRESETS:modes.append(m.group(1))
    return {'output':output,'current':current,'modes':modes}
def apply(mode):
    s=state()
    if not s['output'] or mode not in s['modes']: raise ValueError('Unsupported display mode')
    subprocess.run(['xrandr','--output',s['output'],'--mode',mode],check=True,timeout=5)
def startup():
    s=state()
    try: mode=json.loads((CONFIG/'display.json').read_text())['mode']
    except (OSError,ValueError,KeyError,TypeError):mode=None
    if mode not in s['modes']:mode=next((x for x in PRESETS[:2] if x in s['modes']),None)
    if mode and mode!=s['current']:
        try:apply(mode)
        except (ValueError,OSError,subprocess.SubprocessError):pass
class Preview:
    def __init__(self): self.lock=threading.RLock();self.old=None;self.timer=None
    def begin(self,mode):
        with self.lock:
            self.revert()
            old=state()['current']
            if not old:raise ValueError('Current display mode unknown')
            # Do not change a mode that cannot be restored by xrandr.
            apply(mode);self.old=old
            self.timer=threading.Timer(17,self.revert);self.timer.daemon=True;self.timer.start()
    def revert(self):
        with self.lock:
            if self.timer:self.timer.cancel();self.timer=None
            if self.old:
                old=self.old;self.old=None
                s=state()
                if s['output'] and re.fullmatch(r'\d+x\d+',old):
                    subprocess.run(['xrandr','--output',s['output'],'--mode',old],check=True,timeout=5)
    def confirm(self):
        with self.lock:
            if self.old is None:raise ValueError('No pending mode')
            CONFIG.mkdir(mode=0o700,parents=True,exist_ok=True)
            t=CONFIG/'display.tmp';t.write_text(json.dumps({'mode':state()['current']}));t.replace(CONFIG/'display.json')
            self.old=None
            if self.timer:self.timer.cancel();self.timer=None
if __name__=='__main__':startup()
