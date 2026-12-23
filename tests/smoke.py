import json, os, pathlib, shutil, subprocess, tempfile, time, urllib.request, urllib.error
root = pathlib.Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    t = pathlib.Path(temp)
    shutil.copytree(root / 'launcher', t / 'launcher')
    shutil.copytree(root/'starter-games/star-dash',t/'games/star-dash')
    proc = subprocess.Popen(['python3',str(root/'system/serve.py')],env={**os.environ,'ARCADE_ROOT':temp,'ARCADE_TEST_MODE':'1','ARCADE_CONFIG':str(t/'config')},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def get(port, path):
        return opener.open(f'http://127.0.0.1:{port}{path}',timeout=3).read()
    try:
        for i in range(30):
            try:
                token = json.loads(get(8080,'/api/session'))['token']
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('No launcher')
        assert b'Star Dash' in get(8082,'/')
        assert b'Arcade' in get(8080,'/')
        assert len(get(8082,'/game.js')) > 1000
        def power(origin, token, action='shutdown'):
            req=urllib.request.Request('http://127.0.0.1:8080/api/power',data=json.dumps({'action':action}).encode(),headers={'Origin':origin,'X-Arcade-Token':token,'Content-Type':'application/json'})
            try:
                return opener.open(req,timeout=3).status
            except urllib.error.HTTPError as e:
                return e.code
        assert power('http://evil.example', token)==403
        assert power('http://127.0.0.1:8080','bad')==403
        assert power('http://127.0.0.1:8080',token,'other')==400
        assert power('http://127.0.0.1:8080',token)==204
        def post(path,data,origin='http://127.0.0.1:8080',auth=token):
            req=urllib.request.Request('http://127.0.0.1:8080/api/'+path,data=json.dumps(data).encode(),headers={'Origin':origin,'X-Arcade-Token':auth,'Content-Type':'application/json'})
            try:
                return opener.open(req,timeout=3).status
            except urllib.error.HTTPError as e:
                return e.code
        assert post('display',{'mode':'1280x720'})==204
        assert post('display',{'mode':'bad; reboot'})==400
        assert post('display',{'mode':'1280x720'},origin='http://127.0.0.1:8081')==403
        assert 'games' in json.loads(get(8080,'/api/catalog'))
        assert 'cpu' in json.loads(get(8080,'/api/diagnostics'))
        assert post('catalog-token',{'token':'test-token'})==404
        assert not (t/'config/catalog-token').exists()
        print('Offline runtime, diagnostics, catalog, display and power API smoke test passed.')
    finally:
        proc.terminate()
        proc.wait(timeout=5)
