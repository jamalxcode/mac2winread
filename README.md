# Mac2WinRead — Private APFS Reader 0.2

Windows 11 desktop prototype for reading Apple APFS disks and exporting regular files. **Read-only is a permanent security invariant, not an option.** APFS only; HFS+ is not supported.

## STOP before connecting important media

Use a verified USB/SATA/NVMe-compatible forensic hardware write blocker between the original SSD and the PC. Software cannot prevent Windows, other drivers, firmware or other applications from writing before or during access. Do not initialize, repair or format the disk. Test with a disposable APFS SSD first. Keep an independent backup and use a dedicated offline PC for confidential material.

Physical disk access fails closed unless Windows identifies an external USB non-system/non-boot disk, reports IsReadOnly=true, and the opened read-only handle returns ERROR_WRITE_PROTECT from IOCTL_DISK_IS_WRITABLE. No bypass, write-enable switch, disk attribute changes, filesystem mounting or repair commands. A blocker that does not report these states will be rejected. These checks are additional safeguards, not proof of hardware protection. The app does not set read-only attributes itself.

## Setup
1. Install official CPython 3.12 with Tcl/Tk on Windows. Before attaching sensitive storage, verify the installer signature and prepare the dependency:
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip download --only-binary=:all: --no-deps -r requirements.txt -d wheels
   Get-FileHash .\wheels\*.whl -Algorithm SHA256
   ```
2. Compare the wheel hash against the corresponding published file on https://pypi.org/project/libfsapfs-python/20261030/#files. Review upstream source at https://github.com/libyal/libfsapfs (LGPL-3.0-or-later). The dependency is experimental; a matching hash is not a security audit.
3. Disconnect all network connections. Install from the local wheel and run the synthetic tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pip --disable-pip-version-check install --no-index --find-links=wheels --no-deps -r requirements.txt
   .\.venv\Scripts\python.exe -B -m unittest -v test_reader
   ```
4. Run Run.cmd for raw images. For physical access, run it from an administrator PowerShell, with a verified hardware blocker and non-sensitive test disk. Scan USB drives, select the correct disk, open, select an APFS container and volume, browse, export regular files. Close source before ejecting.

## Security boundaries
- Source handles request GENERIC_READ only; images use rb; the partition adapter refuses writes and truncation; the APFS engine opens in r mode.
- The app has no disk-write, mount, format, repair, attribute-change, network, telemetry, cloud, account or auto-update feature.
- Export is only to a user-selected existing folder on the fixed Windows system drive, rejecting reparse points, unsafe Windows filenames and existing files. SHA-256 compares source stream and saved bytes; it does not prove parser correctness. Destination must be offline, non-synced and preferably encrypted. Exports are not automatically encrypted. Local concurrent tampering is not covered.
- No password persistence, but memory, pagefiles, crash dumps, antivirus, OS services and native dependencies are outside the application's control. No independent security audit.
- GitHub contains application code and synthetic tests only. Never commit SSD contents, disk images, passwords, exported files, logs or confidential samples.

## Validation status
Prototype only: Windows runtime, physical write blocker, real APFS and encrypted-volume integration tests remain pending. The original v0.1 passed synthetic tests, but v0.2 changes must be separately tested. The pinned library is experimental. No compiled EXE is provided. No guarantee against hardware failure, malicious inputs or other OS processes. Test against disposable media and compare hashes against macOS. For high assurance, use a trusted offline Mac or verified hardware-blocked imaging workflow.

## Files
private_apfs.py (GUI and reader), test_reader.py (synthetic unit tests), requirements.txt (pinned engine), Run.cmd (offline launcher), SECURITY.md (non-negotiable safeguards), .gitignore.
