# Pi 4B boot and recovery prototype

This design follows the Raspberry Pi [A/B tryboot flow](https://www.raspberrypi.com/documentation/computers/config_txt.html#autoboot-txt). A bootable factory image and every recovery behavior still require physical verification. Use a spare **32 GB or larger** SD card or USB drive with no other boot media attached. Keep the original single-slot alpha drive intact. This is a new layout, with no automatic save import from earlier media. Never flash the full image over a family's only copy.

## Disk contract

The builder converts pi-gen output into a sparse 24 GiB GPT image. Fixed sizes leave spare room on larger media. The backup GPT initially sits at the image boundary. No resize or GPT relocation runs on the appliance. Check the partition table and firmware on the actual target before rollout.

| Partition | Format | Role |
| --- | --- | --- |
| 1 | FAT32, 64 MiB | /boot/selector with autoboot.txt |
| 2, 3 | FAT32, 512 MiB each | A, B firmware and kernel. Active slot mounts read-only at /boot/firmware |
| 4, 5 | ext4, 6144 MiB each | A, B root |
| 6 | ext4, remainder | /var/lib/arcade including root-only ota, kiosk home, NetworkManager connections and Bluetooth state |

Only A is initialized at the factory. Signed raw payloads are slot-neutral. After verification and read-back, the service fills in card-specific GPT partition UUIDs in the inactive cmdline.txt and fstab. It refuses a mismatched selector, unexpected partition layout, mounted target or unresolved trial. Boot both directions before trusting a new release. Keep user IDs, save formats, Chromium profiles and network settings backward compatible. A/B protects system files only. A new version could still corrupt shared data. Back up partition 6 before testing. The kiosk profile is shared across slots and is outside the OTA trust boundary.

## Boot sequence

Activation requests one firmware trial with `reboot "0 tryboot"` after syncing its marker. The boot service checks device-tree slot and trial values against actual mounts and waits for seven consecutive ready responses three seconds apart. These responses depend on a fresh launcher heartbeat. This checks responsiveness, not game rendering, peripherals, or integrity. With an unhealthy launcher, the service requests a normal reboot and leaves the previous default intact. A reset before commitment should also return to the old slot. A successful trial replaces the selector and records confirmation on data. A normal reboot clears the firmware trial flag before another update can be staged.

## Hardware gate

1. From an owner-controlled test system inspect Pi 4B revision, `vcgencmd bootloader_version` and `vcgencmd bootloader_config`. Require GPT, A/B tryboot and device-tree reporting on the intended USB or SD boot path. Check early Pi 4 revision limitations and EEPROM write protection in the [official bootloader documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#bootloader-configuration). Keep a tested EEPROM recovery card and a copy of the previous config.
2. For early boot coverage, the maintainer can configure `BOOT_WATCHDOG_TIMEOUT` via `sudo -E rpi-eeprom-config --edit` from a trusted maintenance OS on known-compatible firmware. Choose a supported timeout above measured media startup time, reboot and verify the value. The image masks automatic EEPROM updates. It sets `kernel_watchdog_timeout=90` and systemd `RuntimeWatchdogSec=14s`. Confirm the handoff with kernel logs, `wdctl` and `systemctl show -p RuntimeWatchdogUSec`. Test actual resets. Unsupported firmware, hangs before handoff, or a responsive PID 1 with stalled boot dependencies may still require a power cycle.
3. On sacrificial media verify offline cold boot, sustained launcher readiness, Wi-Fi, saves and controller state. Test signed A→B then B→A, failed launcher heartbeat, broken kernel, refused trial, full data partition, interrupted downloads and power cuts during staging, activation, trial and confirmation. Record selected partitions, journal and result at each boot. Verify saves and settings before and after every rollback. Run `python3 tests/test_ab_boot.py` separately for host simulations.
4. A FAT rename plus fsync cannot guarantee power-cut safety. If the selector is damaged, power down and use a trusted host to image the entire medium before repairs. Inspect partition 6's ota/trial, previous records and slot version files. Restore partition 1's autoboot.txt only when the last good slot is known. For A use the file below. For B swap 2 and 3. Sync and unmount before retrying. If uncertain, retain the drive, restore a verified backup on spare media and recover data separately. Do not format partition 6.

```ini
[all]
tryboot_a_b=1
boot_partition=2
[tryboot]
boot_partition=3
```
