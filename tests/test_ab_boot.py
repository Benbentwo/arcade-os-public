"""No root, block devices, live reboots, or Raspberry Pi firmware required."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'updater'))
import ab_boot as boot


def fixture(slot='A', device='/dev/mmcblk0'):
    b, r = boot.SLOTS[slot]
    mounts = {1: '/boot/selector', b: '/boot/firmware', r: '/', 6: '/var/lib/arcade'}
    parts = []
    for i, label in enumerate(boot.NAMES, 1):
        suffix = 'p' if device[-1].isdigit() else ''
        parts.append(dict(path=f'{device}{suffix}{i}', type='part', partuuid=str(i),
                          partlabel=label, mountpoints=[mounts.get(i)], ro=False,
                          size=(512 if i < 4 else 6144) * 1024**2))
    return [dict(type='disk', path=device, pttype='gpt', children=parts)]


class BootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.selector = self.base / 'autoboot.txt'
        self.selector.write_text(boot.selector('A'))
        self.trial = self.base / 'trial'
        self.result = self.base / 'result'
        self.enterContext(patch.multiple(boot, STATE=self.base, SELECTOR=self.selector,
                                         FIRMWARE=self.base))
        self.run_cmd = self.enterContext(patch.object(subprocess, 'run'))
        self.devices = self.enterContext(patch.object(subprocess, 'check_output'))
        self.start('A', False)

    def start(self, slot, trying, device='/dev/mmcblk0'):
        for key, val in [('partition', boot.SLOTS[slot][0]), ('tryboot', int(trying))]:
            (self.base / key).write_bytes(val.to_bytes(4, 'big'))
        self.devices.return_value = boot.json.dumps(dict(blockdevices=fixture(slot, device)))

    def test_target(self):
        self.assertEqual(boot.inactive(), ('B', '/dev/mmcblk0p3', '/dev/mmcblk0p5'))
        self.selector.write_text(boot.selector('B'))
        self.start('B', False, '/dev/sda')
        self.assertEqual(boot.inactive(), ('A', '/dev/sda2', '/dev/sda4'))

    def test_refuse_unsafe_devices(self):
        for i, key, value in [(3, 'mountpoints', ['/media/b']), (5, 'size', 1),
                              (5, 'ro', True), (4, 'mountpoints', [None]),
                              (3, 'path', '/dev/mmcblk0p2'), (1, 'partuuid', '2'),
                              (6, 'partlabel', 'unknown')]:
            with self.subTest(i=i, key=key):
                disk = fixture()
                disk[0]['children'][i-1][key] = value
                with self.assertRaises(RuntimeError):
                    boot.layout(disk, 2)
        with self.assertRaises(RuntimeError):
            boot.arm('A')
        self.run_cmd.assert_not_called()

    def test_configure(self):
        (self.base / 'etc').mkdir()
        cmd = self.base / 'cmdline.txt'
        table = self.base / 'etc/fstab'
        cmd.write_text('root=PARTUUID=@ROOT@ rootwait')
        values = dict(ROOT='5', BOOT='3', DATA='6', SELECTOR='1')
        table.write_text(' '.join(f'PARTUUID=@{k}@' for k in values))
        boot.configure(self.base, self.base, values)
        self.assertEqual(cmd.read_text(), 'root=PARTUUID=5 rootwait')
        self.assertEqual(table.read_text(), 'PARTUUID=5 PARTUUID=3 PARTUUID=6 PARTUUID=1')
        with self.assertRaises(RuntimeError):
            boot.configure(self.base, self.base, values)

    @patch.object(boot.os, 'sync')
    def test_reboot_failure_can_retry(self, sync):
        self.run_cmd.side_effect = OSError
        with self.assertRaises(OSError):
            boot.arm('B')
        self.run_cmd.side_effect = None
        boot.arm('B')
        self.assertEqual(self.trial.read_text(), 'B')
        self.run_cmd.assert_called_with(['/usr/sbin/reboot', '0 tryboot'], check=True)
        with self.assertRaises(RuntimeError):
            boot.inactive()

    @patch.object(boot, 'healthy', return_value=True)
    def test_commit_then_reset_before_result(self, health):
        self.trial.write_text('B')
        self.start('B', True)
        boot.check_boot()
        self.assertEqual(self.selector.read_text(), boot.selector('B'))
        self.assertEqual(self.result.read_text(), 'confirmed')
        self.assertFalse(self.trial.exists())
        self.trial.write_text('B')
        self.result.unlink()
        self.start('B', False)
        boot.check_boot()
        self.assertEqual(self.result.read_text(), 'confirmed')
        self.run_cmd.assert_not_called()

    @patch.object(boot, 'healthy', return_value=False)
    def test_failed_health_reverts(self, health):
        self.trial.write_text('B')
        self.start('B', True)
        with self.assertRaises(RuntimeError):
            boot.check_boot()
        self.assertEqual(self.selector.read_text(), boot.selector('A'))
        self.run_cmd.assert_called_once_with(['systemctl', '--no-block', 'reboot'], check=True)
        self.start('A', False)
        boot.check_boot()
        self.assertEqual(self.result.read_text(), 'rollback')
        self.assertFalse(self.trial.exists())

    @patch.object(boot.time, 'sleep')
    @patch.object(boot.urllib.request, 'build_opener')
    def test_health_requires_stable_heartbeat(self, opener, sleep):
        read = opener.return_value.open.return_value.__enter__.return_value.read
        read.side_effect = [b'{"ready":true}'] * 6 + [OSError()] * 30
        self.assertFalse(boot.healthy())
        read.side_effect = [b'{"ready":true}'] * 7
        self.assertTrue(boot.healthy())


if __name__ == '__main__':
    unittest.main()
