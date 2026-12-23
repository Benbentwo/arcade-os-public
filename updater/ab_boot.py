"""Pi 4B tryboot control. Caller holds /run/arcade-ota.lock for staging."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

STATE = Path('/var/lib/arcade/ota')
SELECTOR = Path('/boot/selector/autoboot.txt')
FIRMWARE = Path('/proc/device-tree/chosen/bootloader')
NAMES = ['arcade-selector', 'arcade-boot-A', 'arcade-boot-B',
         'arcade-root-A', 'arcade-root-B', 'arcade-data']
SLOTS = {'A': (2, 4), 'B': (3, 5)}


def require(condition):
    if not condition:
        raise RuntimeError('Unsafe or unsupported Arcade OS slot layout or trial state')


def other(slot):
    return {'A': 'B', 'B': 'A'}[slot]


def selector(slot):
    return (f'[all]\ntryboot_a_b=1\nboot_partition={SLOTS[slot][0]}\n'
            f'[tryboot]\nboot_partition={SLOTS[other(slot)][0]}\n')


def firmware(name):
    raw = (FIRMWARE / name).read_bytes()
    require(len(raw) == 4)
    return int.from_bytes(raw, 'big')


def layout(disks, partition):
    # Never derive a target from a user-supplied path or a label alone.
    require(partition in (2, 3))
    slot = 'A' if partition == 2 else 'B'
    matches = [d for d in disks if any('/' in p['mountpoints'] for p in d.get('children', []))]
    require(len(matches) == 1)
    disk = matches[0]
    require(disk['type'] == 'disk' and disk['pttype'] == 'gpt')
    parts = {}
    for p in disk['children']:
        require(p['type'] == 'part' and p['partuuid'] and not p.get('children'))
        suffix = 'p' if disk['path'][-1].isdigit() else ''
        index = len(parts) + 1
        require(p['path'] == f"{disk['path']}{suffix}{index}")
        parts[index] = p
    require([p['partlabel'] for p in parts.values()] == NAMES)
    require(len(set(p['partuuid'] for p in parts.values())) == 6)
    for i, mount in [(1, '/boot/selector'), (partition, '/boot/firmware'),
                     (partition + 2, '/'), (6, '/var/lib/arcade')]:
        require(mount in parts[i]['mountpoints'])
    for i in SLOTS[other(slot)]:
        require(not any(parts[i]['mountpoints']) and not parts[i]['ro'])
        require(parts[i]['size'] == (512 if i < 4 else 6144) * 1024**2)
    return slot, parts


def current():
    fields = 'NAME,PATH,TYPE,PTTYPE,PARTLABEL,PARTUUID,MOUNTPOINTS,SIZE,RO'
    disks = json.loads(subprocess.check_output(['lsblk', '-bJ', '-o', fields]))['blockdevices']
    try:
        return layout(disks, firmware('partition'))
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise RuntimeError('Cannot identify slot devices') from exc


def targets():
    slot, parts = current()
    require(firmware('tryboot') == 0 and SELECTOR.read_text() == selector(slot))
    require(not (STATE / 'trial').exists())
    return other(slot), parts


def inactive():
    slot, parts = targets()
    boot, root = SLOTS[slot]
    return slot, parts[boot]['path'], parts[root]['path']


def configure(boot, root, uuids):
    """Bind slot-neutral raw images to this card's generated GPT UUIDs."""
    for file, tokens in [(boot / 'cmdline.txt', ['ROOT']),
                         (root / 'etc/fstab', ['SELECTOR', 'BOOT', 'ROOT', 'DATA'])]:
        text = file.read_text()
        for key in tokens:
            marker = 'PARTUUID=@' + key + '@'
            require(text.count(marker) == 1)
            text = text.replace(marker, 'PARTUUID=' + uuids[key])
        file.write_text(text)


@contextlib.contextmanager
def mounted(part):
    with tempfile.TemporaryDirectory(dir='/run') as directory:
        subprocess.run(['mount', '-o', 'nodev,nosuid,noexec', part['path'], directory], check=True)
        try:
            yield Path(directory)
        finally:
            subprocess.run(['umount', directory], check=True)


def finalize(slot):
    target, parts = targets()
    require(slot == target)
    b, r = SLOTS[slot]
    with mounted(parts[b]) as boot, mounted(parts[r]) as root:
        configure(boot, root, dict(zip(['SELECTOR', 'BOOT', 'ROOT', 'DATA'],
                                      [parts[i]['partuuid'] for i in (1, b, r, 6)])))


def persist(path, text):
    temp = path.with_suffix('.new')
    with temp.open('w') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)
    sync_dir(path.parent)


def sync_dir(folder):
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def arm(slot):
    require(slot == inactive()[0])
    trial = STATE / 'trial'
    try:
        persist(trial, slot)
        os.sync()
        subprocess.run(['/usr/sbin/reboot', '0 tryboot'], check=True)
    except Exception:
        trial.unlink(missing_ok=True)
        sync_dir(STATE)
        raise


def healthy():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    consecutive = 0
    for _ in range(36):
        try:
            with opener.open('http://127.0.0.1:8080/api/health', timeout=1) as response:
                ready = json.loads(response.read(128)) == {'ready': True}
        except (OSError, ValueError):
            ready = False
        consecutive = consecutive + 1 if ready else 0
        if consecutive >= 7:
            return True
        time.sleep(3)
    return False


def check_boot():
    trial = STATE / 'trial'
    trying = firmware('tryboot') == 1
    if not trying and not trial.exists():
        return
    try:
        slot, _ = current()
        requested = trial.read_text()
        require(requested in SLOTS)
        if trying:
            require(requested == slot and SELECTOR.read_text() == selector(other(slot)))
            require(healthy())
            persist(SELECTOR, selector(slot))
        # A reset after selector commit but before result persistence is a success.
        require(SELECTOR.read_text() == selector(slot))
        persist(STATE / 'result', 'confirmed' if requested == slot else 'rollback')
        trial.unlink()
        sync_dir(STATE)
    except Exception:
        if trying:
            subprocess.run(['systemctl', '--no-block', 'reboot'], check=True)
        raise


if __name__ == '__main__':
    with open('/run/arcade-ota.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check_boot()
