"""Local HTTP and service boundary tests. No system changes or network needed."""
import http.client
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'system'))
import serve
import settings_api as api


class SettingsTest(unittest.TestCase):
    def test_health_and_origin(self):
        server = serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.LauncherHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(path, body=None, origin=serve.ORIGIN, token=serve.TOKEN, site='same-origin'):
            c = http.client.HTTPConnection(*server.server_address, timeout=2)
            headers = {'Host': '127.0.0.1:8080', 'Origin': origin, 'Sec-Fetch-Site': site,
                       'Content-Type': 'application/json', 'X-Arcade-Token': token}
            c.request('POST' if body is not None else 'GET', '/api/' + path,
                      json.dumps(body) if body is not None else None, headers)
            response = c.getresponse()
            self.assertEqual(response.getheader('X-Frame-Options'), 'DENY')
            content = response.read()
            c.close()
            return response.status, json.loads(content) if response.status == 200 else None

        with patch.object(api, 'LAST_BEAT', None), patch.object(serve, 'TEST', True):
            self.assertEqual(request('health'), (200, {'ready': False}))
            for path in ('session', 'health', 'update'):
                self.assertEqual(request(path, site='same-site')[0], 403)
                self.assertEqual(request(path, origin='http://127.0.0.1:8081')[0], 403)
            for path in ('heartbeat', 'wifi', 'update'):
                for port in (8081, 8082):
                    self.assertEqual(request(path, {}, origin=f'http://127.0.0.1:{port}')[0], 403)
                self.assertEqual(request(path, {}, token='')[0], 403)
            self.assertEqual(request('heartbeat', {})[0], 204)
            self.assertEqual(request('health'), (200, {'ready': True}))
            api.LAST_BEAT -= 16
            self.assertEqual(request('health'), (200, {'ready': False}))
            self.assertEqual(request('wifi', {'action': 'scan'})[0], 503)
            self.assertEqual(request('update', {'action': 'activate'})[0], 503)

    def test_update_allowlist(self):
        with TemporaryDirectory() as temp, patch.object(api, 'STATUS', Path(temp) / 'status'), \
                patch.object(api.subprocess, 'run') as run:
            self.assertEqual(api.status(False)['state'], 'disabled')
            with self.assertRaises(KeyError):
                api.update({'action': 'start ssh.service'}, False)
            with self.assertRaises(ValueError):
                api.update({'action': 'check', 'source': 'untrusted'}, False)
            api.STATUS.write_text('{"state":"available","extra":"private"}')
            self.assertEqual(api.status(False), {'state': 'available'})
            with self.assertRaises(OSError):
                api.update({'action': 'activate'}, False)
            run.assert_not_called()
            for action, state in [('check', 'idle'), ('stage', 'available'), ('activate', 'ready')]:
                api.STATUS.write_text(json.dumps({'state': state}))
                api.update({'action': action}, False)
                self.assertEqual(run.call_args.args[0][-1], f'arcade-update@{action}.service')
                self.assertFalse(run.call_args.kwargs.get('shell'))

    def test_wifi(self):
        for password in ('short', 'x' * 65, 'x' * 64, 'abcde\n12345'):
            with self.assertRaises(ValueError):
                api.wifi({'action': 'connect', 'ssid': 'test', 'password': password}, True)
        # NetworkManager D-Bus fake. Only a successful activation may persist.
        bus = MagicMock()
        dbus = SimpleNamespace(Interface=lambda obj, name: obj, PROPERTIES_IFACE='props',
                               Array=lambda values, **kw: values, ByteArray=bytes, DBusException=OSError)
        nm, radio, ap, other, active, profile = [MagicMock() for _ in range(6)]
        instances = {api.ROOT: nm, '/dev': radio, '/ap': ap, '/other': other,
                     '/active': active, '/profile': profile}
        bus.get_object.side_effect = lambda name, path: instances[path]
        nm.GetDevices.return_value = ['/dev']
        radio.Get.side_effect = lambda _, key: {'DeviceType': 2, 'LastScan': 0,
                                               'ActiveAccessPoint': '/ap', 'State': 100}[key]
        radio.RequestScan.side_effect = OSError()
        radio.GetAllAccessPoints.return_value = ['/ap', '/other']
        ap.GetAll.return_value = {'Ssid': b'<Home>', 'RsnFlags': 256, 'Strength': 85}
        other.GetAll.return_value = {'Ssid': b'Open', 'RsnFlags': 0, 'Strength': 90}
        self.assertEqual(api._wifi(bus, dbus, {'action': 'scan'}),
                         {'networks': ['<Home>'], 'connected': '<Home>'})
        nm.AddAndActivateConnection2.return_value = '/profile', '/active', {}
        data = {'action': 'connect', 'ssid': '<Home>', 'password': 'x' * 8}
        active.Get.return_value = 4
        with self.assertRaises(OSError):
            api._wifi(bus, dbus, data)
        profile.Delete.assert_called_once()
        profile.Save.assert_not_called()
        active.Get.return_value = 2
        self.assertEqual(api._wifi(bus, dbus, data), {'connected': '<Home>'})
        profile.Save.assert_called_once()
        self.assertEqual(nm.AddAndActivateConnection2.call_args.args[-1], {'persist': 'memory'})


if __name__ == '__main__':
    unittest.main()
