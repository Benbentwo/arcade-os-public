"""Trusted launcher operations. Never pass Wi-Fi secrets through a command line."""
import json
from pathlib import Path
import re
import subprocess
import threading
import time

STATUS = Path('/run/arcade-update/status.json')
UNITS = {'check': 'arcade-update@check.service',
         'stage': 'arcade-update@stage.service',
         'activate': 'arcade-update@activate.service'}
LAST_BEAT = None
WIFI_LOCK = threading.Lock()
NM = 'org.freedesktop.NetworkManager'
ROOT = '/org/freedesktop/NetworkManager'
WIRELESS = NM + '.Device.Wireless'


def heartbeat():
    global LAST_BEAT
    LAST_BEAT = time.monotonic()


def health():
    return {'ready': LAST_BEAT is not None and time.monotonic() - LAST_BEAT < 15}


def status(test):
    if not test:
        try:
            with STATUS.open(encoding='utf-8') as f:
                data = json.loads(f.read(8192))
            if isinstance(data, dict) and isinstance(data.get('state'), str):
                return {k: data[k] for k in ('state', 'current', 'version', 'progress', 'message')
                        if k in data and type(data[k]) in (str, int)}
        except (OSError, ValueError):
            pass
    return {'state': 'disabled', 'message': 'Update service unavailable. Installed games work offline.'}


def update(data, test):
    if set(data) != {'action'}:
        raise ValueError()
    action = data['action']
    unit = UNITS[action]
    state = status(test)['state']
    if (test or state in ('disabled', 'checking', 'downloading', 'staging', 'activating')
            or (action == 'stage' and state != 'available')
            or (action == 'activate' and state != 'ready')):
        raise OSError()
    # Wait for the short activation job. A skipped/busy job must unlock Play.
    options = [] if action == 'activate' else ['--no-block']
    subprocess.run(['/usr/bin/systemctl', *options, 'start', unit],
                   capture_output=True, timeout=None if action == 'activate' else 8, check=True)


def wifi(data, test):
    if data != {'action': 'scan'}:
        if (set(data) != {'action', 'ssid', 'password'} or data['action'] != 'connect'
                or not isinstance(data['ssid'], str) or not 1 <= len(data['ssid'].encode()) <= 32
                or not isinstance(data['password'], str)
                or not re.fullmatch(r'[ -~]{8,63}|[0-9a-fA-F]{64}', data['password'])):
            raise ValueError()
    if test or not WIFI_LOCK.acquire(blocking=False):
        raise OSError()
    try:
        # Separate bus connection per request. Do not propagate D-Bus error details.
        import dbus
        bus = dbus.SystemBus(private=True)
        try:
            return _wifi(bus, dbus, data)
        finally:
            bus.close()
    except Exception:
        raise OSError() from None
    finally:
        WIFI_LOCK.release()


def _wifi(bus, dbus, data):
    def interface(path, name):
        return dbus.Interface(bus.get_object(NM, path), name)

    def prop(path, name, key):
        return interface(path, dbus.PROPERTIES_IFACE).Get(name, key)

    manager = interface(ROOT, NM)
    device = next(d for d in manager.GetDevices() if prop(d, NM + '.Device', 'DeviceType') == 2)
    radio = interface(device, WIRELESS)
    if data['action'] == 'scan':
        previous = prop(device, WIRELESS, 'LastScan')
        try:
            radio.RequestScan({})
        except dbus.DBusException:
            pass  # NetworkManager rate limits scans. Use its current cache.
        else:
            for _ in range(20):
                if prop(device, WIRELESS, 'LastScan') != previous:
                    break
                time.sleep(.25)
    active = prop(device, WIRELESS, 'ActiveAccessPoint')
    connected = None
    networks = {}
    for path in radio.GetAllAccessPoints():
        try:
            ap = interface(path, dbus.PROPERTIES_IFACE).GetAll(NM + '.AccessPoint')
            ssid = bytes(ap['Ssid']).decode('utf-8')
        except (UnicodeError, dbus.DBusException):
            continue
        if not ssid or not ssid.isprintable():
            continue
        if path == active and prop(device, NM + '.Device', 'State') == 100:
            connected = ssid
        # Only offer WPA2 Personal (RSN + KEY_MGMT_PSK), never fall back to open.
        if ap['RsnFlags'] & 0x100 and (ssid not in networks or ap['Strength'] > networks[ssid][0]):
            networks[ssid] = (int(ap['Strength']), path)
    if data['action'] == 'scan':
        return {'connected': connected,
                'networks': sorted(networks, key=lambda s: -networks[s][0])[:64]}

    ssid = data['ssid']
    profile = {
        'connection': {'type': '802-11-wireless', 'id': ssid},
        '802-11-wireless': {'ssid': dbus.ByteArray(ssid.encode())},
        '802-11-wireless-security': {'key-mgmt': 'wpa-psk', 'psk': data['password'],
                                     'proto': dbus.Array(['rsn'], signature='s')},
    }
    path, activation, _ = manager.AddAndActivateConnection2(
        profile, device, networks[ssid][1], {'persist': 'memory'})
    connection = interface(path, NM + '.Settings.Connection')
    try:
        for _ in range(70):
            state = prop(activation, NM + '.Connection.Active', 'State')
            if state == 2:
                connection.Save()
                return {'connected': ssid}
            if state in (3, 4):
                break
            time.sleep(.5)
        raise OSError()
    except Exception:
        connection.Delete()
        raise
