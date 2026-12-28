# WinPack Studio

![WinPack Studio Banner](assets/banner.png)

**Windows Executable, Inno Setup Installer & Portable Package Builder**

## Screenshots

![Main Interface](assets/screenshot_01.png)

## Features
- AST-Based Python Project Scanner & Third-Party Dependency Detector
- Host Toolchain Inspector (Python, PyInstaller, Nuitka, Inno Setup ISCC, signtool)
- PyInstaller & Nuitka One-File / One-Dir Command Generator
- Automated Inno Setup (.iss) Installer Script & Authenticode Signing Templates
- Portable ZIP Packager with SHA-256 Checksum Generation

## Architecture
```mermaid
flowchart LR
    UI[Desktop WebView / Browser UI] --> API[FastAPI Local Engine 127.0.0.1:8209]
    API --> Core[Core Processing & Storage Layer]
    Core --> Disk[Local Files / SQLite / Exports]
```

## Quick Start (Windows)
```bash
git clone https://github.com/mdrakibasr/winpack-studio.git
cd winpack-studio
pip install -r requirements.txt
python app.py
```
Or double-click `Launch_winpack-studio.bat` to open as a standalone Windows desktop window.

## Testing
```bash
python tests/test_app.py
```

## Known Limitations
- Compiling native .exe or setup.exe requires installing PyInstaller/Nuitka and Inno Setup 6 on the host machine.
- Unsigned executables trigger Windows SmartScreen warnings until signed with a valid certificate.

## Security & Privacy
- Binds strictly to `127.0.0.1` (local loopback only).
- See [SECURITY.md](SECURITY.md) for reporting guidelines.

## License
MIT License — see [LICENSE](LICENSE).
