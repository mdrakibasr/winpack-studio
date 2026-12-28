from __future__ import annotations

import ast
import hashlib
import shutil
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
import uvicorn

APP_DIR = Path(__file__).parent
DATA_DIR = APP_DIR / "data"
ARTIFACTS_DIR = DATA_DIR / "artifacts"
SAMPLE_PROJ = DATA_DIR / "sample_hello_app"
for d in (DATA_DIR, ARTIFACTS_DIR, SAMPLE_PROJ):
    d.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "winpack.db"
app = FastAPI(title="WinPack Studio", version="1.0.0")


def init_env() -> None:
    sample_main = SAMPLE_PROJ / "main.py"
    if not sample_main.exists():
        sample_main.write_text(
            'import json\nimport pathlib\n\ndef main():\n    print("Hello from Sample Packaged App!")\n\nif __name__ == "__main__":\n    main()\n',
            encoding="utf-8",
        )
    with sqlite3.connect(str(DB_PATH)) as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                engine TEXT NOT NULL,
                mode TEXT NOT NULL,
                windowed INTEGER NOT NULL,
                version TEXT NOT NULL,
                publisher TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        c.execute(
            "INSERT OR IGNORE INTO presets (name, engine, mode, windowed, version, publisher, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("Default Desktop GUI (One-File)", "pyinstaller", "onefile", 1, "1.0.0", "Independent Developer", datetime.now().strftime("%Y-%m-%d %H:%M")),
        )


init_env()


def detect_toolchains() -> Dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "pyinstaller": shutil.which("pyinstaller") or "Not installed (pip install pyinstaller)",
        "nuitka": shutil.which("nuitka") or "Not installed (pip install nuitka)",
        "inno_setup_iscc": shutil.which("ISCC") or "Not installed (install Inno Setup 6)",
        "signtool": shutil.which("signtool") or "Not installed (Windows SDK required for code signing)",
    }


def analyze_project(project_dir: Path) -> Dict[str, Any]:
    if not project_dir.exists() or not project_dir.is_dir():
        raise HTTPException(400, "Project directory does not exist")
    py_files = sorted(p for p in project_dir.rglob("*.py") if "__pycache__" not in p.parts and ".venv" not in p.parts)
    imports = set()
    for f in py_files[:100]:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="ignore"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.add(node.module.split(".")[0])
        except SyntaxError:
            pass
    stdlib = set(getattr(sys, "stdlib_module_names", set()))
    third_party = sorted(i for i in imports if i not in stdlib)
    entry_candidates = [str(p.relative_to(project_dir)) for p in py_files if p.name in {"main.py", "app.py", "__main__.py"}]
    return {
        "path": str(project_dir),
        "python_files": len(py_files),
        "entry_candidates": entry_candidates or ([str(py_files[0].relative_to(project_dir))] if py_files else []),
        "detected_imports": sorted(imports),
        "third_party_dependencies": third_party,
    }


@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    with sqlite3.connect(str(DB_PATH)) as c:
        c.row_factory = sqlite3.Row
        presets = [dict(r) for r in c.execute("SELECT * FROM presets ORDER BY id DESC").fetchall()]
    artifacts = [
        {"name": p.name, "size_kb": round(p.stat().st_size / 1024, 1)}
        for p in sorted(ARTIFACTS_DIR.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True)
    ]
    return {
        "toolchains": detect_toolchains(),
        "default_project": str(SAMPLE_PROJ),
        "presets": presets,
        "artifacts": artifacts,
    }


@app.post("/api/analyze")
def api_analyze(project_path: str = Form(...)) -> Dict[str, Any]:
    return analyze_project(Path(project_path))


@app.post("/api/generate-scripts")
def api_generate_scripts(
    project_path: str = Form(...),
    entry_file: str = Form("main.py"),
    app_name: str = Form("MyDesktopApp"),
    version: str = Form("1.0.0"),
    publisher: str = Form("My Studio"),
    engine: str = Form("pyinstaller"),
    mode: str = Form("onefile"),
    windowed: bool = Form(True),
) -> Dict[str, Any]:
    pdir = Path(project_path)
    if not pdir.exists():
        raise HTTPException(400, "Project path not found")

    if engine == "nuitka":
        cmd = f'python -m nuitka --standalone {"--onefile " if mode == "onefile" else ""}{"--windows-console-mode=disable " if windowed else ""}--output-filename={app_name}.exe "{pdir / entry_file}"'
    else:
        cmd = f'pyinstaller --name "{app_name}" {"--onefile " if mode == "onefile" else "--onedir "}{"--windowed " if windowed else "--console "}"{pdir / entry_file}"'

    iss = f"""; Inno Setup Script generated by WinPack Studio
[Setup]
AppName={app_name}
AppVersion={version}
AppPublisher={publisher}
DefaultDirName={{autopf}}\\{app_name}
DefaultGroupName={app_name}
OutputBaseFilename={app_name}_Setup_{version}
Compression=lzma
SolidCompression=yes

[Files]
Source: "dist\\{app_name}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{group}}\\{app_name}"; Filename: "{{app}}\\{app_name}.exe"
"""
    iss_path = ARTIFACTS_DIR / f"{app_name}_{version}.iss"
    iss_path.write_text(iss, encoding="utf-8")

    return {
        "build_command": cmd,
        "inno_script_file": iss_path.name,
        "inno_script": iss,
        "codesign_command": f'signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f "YourCert.pfx" "dist\\{app_name}.exe"',
        "unsigned_warning": "Unsigned Windows executables trigger Microsoft SmartScreen warnings. Sign release binaries with a legitimate Authenticode certificate before public distribution.",
    }


@app.post("/api/package-portable")
def api_package_portable(project_path: str = Form(...), app_name: str = Form("MyDesktopApp"), version: str = Form("1.0.0")) -> Dict[str, Any]:
    pdir = Path(project_path)
    if not pdir.exists() or not pdir.is_dir():
        raise HTTPException(400, "Project directory not found")
    zip_name = f"{app_name}-{version}-portable.zip"
    zip_path = ARTIFACTS_DIR / zip_name
    count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in pdir.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts:
                zf.write(p, p.relative_to(pdir))
                count += 1
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_file = ARTIFACTS_DIR / f"{app_name}-{version}-SHA256.txt"
    sha_file.write_text(f"{sha}  {zip_name}\n", encoding="utf-8")
    return {
        "zip_file": zip_name,
        "files_packed": count,
        "sha256": sha,
        "checksum_file": sha_file.name,
        "size_kb": round(zip_path.stat().st_size / 1024, 1),
    }


@app.get("/api/download/{name}")
def download(name: str):
    p = ARTIFACTS_DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404, "Artifact not found")
    return FileResponse(str(p), filename=p.name)


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>WinPack Studio — Windows Packaging & Installer Builder</title>
<style>
:root{--bg:#0b1120;--panel:#111827;--card:#1e293b;--text:#f8fafc;--muted:#94a3b8;--accent:#8b5cf6;--warn:#f59e0b;--border:#334155;}
*{box-sizing:border-box;font-family:'Segoe UI',system-ui,sans-serif;}
body{margin:0;background:var(--bg);color:var(--text);padding:22px 28px;}
header{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;border-bottom:1px solid var(--border);padding-bottom:12px;}
.brand{font-size:22px;font-weight:800;color:var(--accent);}
.warnbox{background:rgba(245,158,11,.12);border:1px solid var(--warn);padding:10px 14px;border-radius:8px;font-size:12px;margin-bottom:16px;}
.grid{display:grid;grid-template-columns:1.1fr 1.2fr;gap:18px;}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:18px;margin-bottom:16px;}
h2{margin:0 0 12px 0;font-size:16px;}
label{display:block;font-size:12px;color:var(--muted);margin-top:8px;}
input,select{width:100%;padding:8px 10px;margin-top:4px;border-radius:6px;border:1px solid var(--border);background:var(--card);color:var(--text);}
.btn{background:var(--accent);color:#fff;border:none;padding:9px 15px;border-radius:8px;font-weight:700;cursor:pointer;margin-top:12px;}
.btn.sec{background:var(--card);border:1px solid var(--border);}
pre{background:#020617;border:1px solid var(--border);padding:12px;border-radius:8px;overflow:auto;font-size:12px;color:#c4b5fd;white-space:pre-wrap;}
.tool-row{display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--border);font-size:13px;}
</style>
</head>
<body>
<header>
  <div><div class="brand">WinPack Studio</div><div style="font-size:12px;color:var(--muted);">Python Dependency Scanner • PyInstaller & Nuitka Config • Inno Setup .iss • SHA-256 Portable Packaging</div></div>
</header>
<div class="warnbox"><strong>Compliance & Security Notice:</strong> Only package software you own or have explicit license permission to redistribute. Unsigned executables may trigger Windows SmartScreen warnings until signed with a valid Authenticode certificate.</div>
<div class="grid">
  <div>
    <div class="card">
      <h2>1. Project & Packaging Configuration</h2>
      <label>Local Python Project Folder</label><input id="projPath"/>
      <button class="btn sec" onclick="analyze()">Scan Dependencies & Entry Points</button>
      <div id="scanOut" style="margin-top:10px;font-size:12px;color:#a7f3d0;"></div>
      <label>Entry Script</label><input id="entryFile" value="main.py"/>
      <label>Application Name</label><input id="appName" value="SampleDesktopApp"/>
      <label>Version</label><input id="appVer" value="1.0.0"/>
      <label>Publisher</label><input id="appPub" value="Md. Rakibul Islam"/>
      <label>Build Engine</label><select id="engine"><option value="pyinstaller">PyInstaller</option><option value="nuitka">Nuitka</option></select>
      <label>Bundle Mode</label><select id="mode"><option value="onefile">One-File Executable</option><option value="onedir">Directory Bundle</option></select>
      <div style="display:flex;gap:10px;">
        <button class="btn" onclick="genScripts()">Generate Build & Inno .iss</button>
        <button class="btn sec" onclick="packPortable()">Build Portable ZIP + SHA-256</button>
      </div>
    </div>
    <div class="card">
      <h2>Host Toolchain Detection</h2>
      <div id="tools"></div>
    </div>
  </div>
  <div>
    <div class="card">
      <h2>2. Generated Build Command & Inno Setup Script</h2>
      <label>Executable Build Command</label><pre id="cmdOut">Click "Generate Build & Inno .iss" to preview commands.</pre>
      <label>Inno Setup Installer Script (.iss)</label><pre id="issOut"></pre>
      <label>Optional Authenticode Signing Command</label><pre id="signOut"></pre>
    </div>
    <div class="card">
      <h2>3. Output Artifacts & SHA-256 Checksums</h2>
      <div id="packOut" style="font-size:13px;color:#a7f3d0;margin-bottom:10px;"></div>
      <div id="artList"></div>
    </div>
  </div>
</div>
<script>
async function loadStatus(){
  const s = await (await fetch('/api/status')).json();
  if(!projPath.value) projPath.value = s.default_project;
  tools.innerHTML = Object.entries(s.toolchains).map(([k,v])=>`<div class="tool-row"><strong>${k}</strong><span style="color:var(--muted);">${v}</span></div>`).join('');
  artList.innerHTML = s.artifacts.map(a=>`<div class="tool-row"><span>${a.name} (${a.size_kb} KB)</span><a href="/api/download/${a.name}" style="color:var(--accent);">Download</a></div>`).join('') || '<div style="font-size:12px;color:var(--muted);">No artifacts generated yet.</div>';
}
async function analyze(){
  const fd = new FormData(); fd.append('project_path', projPath.value);
  const r = await (await fetch('/api/analyze', {method:'POST', body:fd})).json();
  if(r.entry_candidates && r.entry_candidates.length) entryFile.value = r.entry_candidates[0];
  scanOut.textContent = `Scanned ${r.python_files} Python files | Imports: ${r.detected_imports.join(', ') || 'none'} | 3rd-party: ${r.third_party_dependencies.join(', ') || 'stdlib only'}`;
}
async function genScripts(){
  const fd = new FormData();
  fd.append('project_path', projPath.value); fd.append('entry_file', entryFile.value);
  fd.append('app_name', appName.value); fd.append('version', appVer.value);
  fd.append('publisher', appPub.value); fd.append('engine', engine.value); fd.append('mode', mode.value);
  const r = await (await fetch('/api/generate-scripts', {method:'POST', body:fd})).json();
  cmdOut.textContent = r.build_command; issOut.textContent = r.inno_script; signOut.textContent = r.codesign_command;
  loadStatus();
}
async function packPortable(){
  const fd = new FormData(); fd.append('project_path', projPath.value); fd.append('app_name', appName.value); fd.append('version', appVer.value);
  const r = await (await fetch('/api/package-portable', {method:'POST', body:fd})).json();
  packOut.innerHTML = `Packed <strong>${r.zip_file}</strong> (${r.files_packed} files, ${r.size_kb} KB)<br/>SHA-256: <code>${r.sha256}</code>`;
  loadStatus();
}
loadStatus();
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8209)
