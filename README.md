# Mac2WinRead 0.2 — Offline APFS reader

**Prototype. Do not use with your only copy of sensitive data.** Windows 11, Apple APFS USB SSDs only. No HFS+, permanent exports, raw image mode, background service, cloud access, updater or network client. Source code only; no EXE yet.

## Mandatory security policy
- The original SSD is never intentionally written to, mounted, repaired or formatted by this app. No write mode or override. Only external USB non-boot/non-system disks are considered. Windows must report IsReadOnly=true and a read-only device handle must return ERROR_WRITE_PROTECT to IOCTL_DISK_IS_WRITABLE. A verified compatible forensic hardware write blocker is mandatory. Some blockers will fail these checks and be refused. Software alone cannot prevent other Windows components from writing, especially before the app opens the disk.
- The app refuses active network adapters reported by Windows and checks during use. This is an additional guard, not an independently verified network sandbox. Physically disconnect Ethernet, disable Wi-Fi, mobile networking, VPN and virtual adapters before attaching the disk; keep the computer offline throughout the session and cleanup.
- Data is copied only into the dedicated fixed local system-drive folder %LOCALAPPDATA%\Mac2WinRead.session. No user-selectable network, cloud, removable or permanent destination. Unsafe names, links and reparse points are refused; existing files never overwritten. SHA-256 copy verification. Do not open copied files in cloud-connected apps or move copies outside the workspace.
- Close / clean before eject releases the source and deletes the workspace. The app checks source identity and network status periodically and attempts the same cleanup if it detects removal or connection changes. On ordinary exit and next launch it cleans its workspace. Interrupted I/O, open files, OS failures, abrupt power loss or crashes may delay cleanup. Keep PC offline until cleanup succeeds. Cleanup removes only the designated app folder, not any original or other files. Do not store other files there.
- Ordinary deletion is not secure erasure, especially on SSDs. BitLocker or equivalent full-volume encryption, trusted dedicated offline Windows installation, disabled cloud sync, and controlled indexing/backup/crash-dump/pagefile behavior are recommended. Native library, firmware, Windows, other applications and local concurrent tampering are outside the app's control. No independent audit or guarantee of zero data remnants.
- GitHub is for code, documentation and synthetic tests only, never real SSD data, disk images, credentials, logs or exports.

## Prepare on Windows before connecting the SSD
Install official Python 3.12 with Tk. Verify the installer signature and download the experimental libfsapfs dependency:
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --no-deps -r requirements.txt -d wheels
Get-FileHash .\wheels\*.whl -Algorithm SHA256
```
Compare wheel hash against PyPI file metadata at https://pypi.org/project/libfsapfs-python/20261030/#files; review upstream https://github.com/libyal/libfsapfs. The wheel may be unavailable for your Windows architecture. Then disconnect all networking, install offline and run synthetic tests:
```powershell
.\.venv\Scripts\python.exe -m pip --disable-pip-version-check install --no-index --find-links=wheels --no-deps -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest -v test_reader
```
Run Run.cmd from an administrator terminal. Use a disposable hardware-write-blocked APFS SSD, scan, open, browse, copy, close/clean, then safely eject using Windows. Do not initialize, format or repair the SSD in Windows.

## Validation
No Windows physical SSD, actual APFS volume, encrypted volume, hardware-blocker, disconnection or security integration test has been completed for v0.2. The native parser is experimental and may not support all APFS structures. Synthetic tests cover only selected safeguards. No production assurance; validate on non-sensitive media first and compare copies against macOS.
