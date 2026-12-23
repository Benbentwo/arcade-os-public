# Console Settings

## Connect to Wi-Fi

Open Settings → Wi-Fi → Find networks. Select a visible WPA2 Personal network. Move with the D-pad or arrow keys and select with Choose or Enter. Use ABC to change case, Symbols for punctuation and Delete for corrections. Select Connect. Back or Esc closes the dialog. A USB keyboard can also type directly into the password field.

This alpha supports printable UTF-8 network names and WPA2 Personal with 8–63 printable ASCII characters or 64 hex digits. Hidden networks, open networks, enterprise sign-in, WPA3-only networks and captive portals are unsupported. Use Ethernet when needed. Installed games remain available offline.

The launcher sends the password over its loopback API, clears the field on submission or cancellation and passes the credential to NetworkManager over the system bus. NetworkManager saves a successful connection on the console for automatic reconnection. Closing the dialog during a connection attempt lets it finish. Do not share network profiles, browser traces or data partition images. Check the configured wireless country before distributing a device.

## Update the console

Open Settings → System updates. A provisioned console can check for updates and download an available version. An update may also download in the background. Continue playing until ready. Return to Settings, select Restart to install and confirm. Keep power connected. If the previous version is restored, check the reported version and wait for a newer release. Check network connectivity, clock and storage if a download fails. A console without an update source needs maintainer provisioning.

The browser cannot select an update URL, command or file. The launcher accepts fixed actions through the same-origin session API and starts the matching systemd units. The local kiosk session has NetworkManager permissions to scan, control networking and modify connections. This design assumes a trusted kiosk account. Web-origin checks do not isolate other native processes under that account.

## Verify

Run `python3 tests/settings_test.py` and `node --test tests/settings_test.js` from the repository root. These use simulated services. For the optional browser smoke test, install Playwright for Python and its Chromium browser on a development machine. Start `ARCADE_ROOT="$PWD" ARCADE_TEST_MODE=1 python3 system/serve.py`, then run `python3 tests/settings_browser.py` in another terminal. The smoke test simulates update and Wi-Fi responses. Do not use a production launcher.

On a Pi, verify the active kiosk session can scan and connect without a privilege prompt. Test bad passwords, disconnects, boot-time reconnect, controller-only entry at 720p and switching OS slots with a saved profile. Confirm the launcher shows download progress, stays playable during staging and restarts only after confirmation. Test a stalled launcher on a trial boot and confirm recovery. These hardware checks are pending.
