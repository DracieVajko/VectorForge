# Installing VectorForge

Files are on the
[Releases page](https://github.com/DracieVajko/VectorForge/releases).

| System | Recommended file | Also available |
|---|---|---|
| Windows 10/11 x64 | `VectorForge_0.3.0_x64-setup.exe` | `VectorForge_0.3.0_x64_en-US.msi` |
| macOS 11+ Apple Silicon (M1 and newer) | `VectorForge_0.3.0_aarch64.dmg` | |
| macOS 11+ Intel | `VectorForge_0.3.0_x64.dmg` | |
| Linux x64 | `VectorForge_0.3.0_amd64.AppImage` | `.deb`, `.rpm` |

You do not need Python, Node.js or Rust. The files are not signed with a paid
certificate, so Windows and macOS warn before the first start. To check a file,
compare its SHA-256 with `SHA256SUMS` on the same page
(`Get-FileHash file` in PowerShell, `shasum -a 256 file` elsewhere).

## Windows

1. Run `VectorForge_0.3.0_x64-setup.exe`. It installs for your account only and
   needs no administrator rights.
2. If a blue SmartScreen window appears, choose *More info → Run anyway*.
3. Type **VectorForge** in the Start menu.

If the window stays empty, install
[WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) from
Microsoft. Windows 10 and 11 normally have it.

## macOS

1. Open the `.dmg` and drag **VectorForge** to *Applications*.
2. Open it. macOS refuses the first time.
3. Open *System Settings → Privacy & Security*, scroll down and choose
   *Open Anyway*.

If macOS says the app is damaged, it has only marked it as downloaded:

```bash
xattr -dr com.apple.quarantine /Applications/VectorForge.app
```

## Linux

The files are built on Ubuntu 22.04 and need the same or a newer system.

```bash
# AppImage
chmod +x VectorForge_0.3.0_amd64.AppImage
./VectorForge_0.3.0_amd64.AppImage

# Debian, Ubuntu
sudo apt install ./VectorForge_0.3.0_amd64.deb

# Fedora
sudo dnf install ./VectorForge-0.3.0-1.x86_64.rpm
```

If the AppImage does not start, install WebKitGTK 4.1
(`libwebkit2gtk-4.1-0` on Debian and Ubuntu, `webkit2gtk4.1` on Fedora,
`webkit2gtk-4.1` on Arch).

## Updating

*Menu → Settings → Updates → Look for updates*. The app downloads the
new version, compares it with `SHA256SUMS`, installs it and opens again. On
Linux a deb or rpm asks for the system password; the AppImage must be in a folder
you can write to. On a Mac, move VectorForge to Applications first. A copy built
from source and the Windows MSI open the download page. Projects and settings
stay.

The checksum shows that the file arrived undamaged. It does not protect you if
someone took over the GitHub account, because the checksum is published there
too.

## Uninstalling

- **Windows:** *Settings → Apps → Installed apps → VectorForge → Uninstall*.
- **macOS:** first turn off *Start after signing in* in the app if you used it,
  then move the app to the Bin.
- **Linux:** delete the AppImage, or `sudo apt remove vector-forge` /
  `sudo dnf remove vector-forge`.

## Where your work is kept

| System | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\VectorForge` |
| macOS | `~/Library/Application Support/VectorForge` |
| Linux | `~/.local/share/VectorForge` |

It holds projects, settings, background jobs and logs. Uninstalling leaves it;
delete it yourself to remove everything. On Windows the program is installed in
the same folder, so uninstall first.

## Search and starting with the computer

*Settings → General → System* shows whether the app is in the system search and can start
when you sign in. Starting with the computer is off by default.

| System | Search entry | Start entry |
|---|---|---|
| Windows | Start menu shortcut | shortcut in the Startup folder, also in Task Manager |
| macOS | the app in *Applications*, or an alias in `~/Applications` | `~/Library/LaunchAgents/dev.vectorforge.desktop.plist` |
| Linux | `~/.local/share/applications/vectorforge-desktop.desktop` | `~/.config/autostart/vectorforge-desktop.desktop` |

If you move the app, the entries are corrected the next time you open it.

## Reading text (optional)

Replacing text in a picture with real letters needs Tesseract, a free program
that is not included. Everything else works without it.

- Windows: `winget install UB-Mannheim.TesseractOCR`
- macOS: `brew install tesseract`
- Debian, Ubuntu: `sudo apt install tesseract-ocr`
- Fedora: `sudo dnf install tesseract`

Then turn it on in *Settings → Text recognition*.

## "The part of the app that processes pictures is not running"

The window and the engine are two programs. Choose *Start it again* in the
message. If it does not help, your antivirus may have blocked
`vectorforge-sidecar`; allow it and open the app again. Logs are in the `logs`
folder of your data folder.

## Running from source

Python 3.12+, Node.js 22.19+, Rust stable and the
[Tauri prerequisites](https://v2.tauri.app/start/prerequisites/):

```bash
python scripts/setup_dev.py          # add --with-packaging to build installers
cd apps/desktop && npm run tauri dev
python scripts/package_local.py      # installer for this computer
```

More: [desktop](../apps/desktop/README.md), [engine](../backend/README.md),
[packaging](../packaging/README.md).
