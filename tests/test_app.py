import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app import app


def test_winpack() -> None:
    client = TestClient(app)
    s = client.get("/api/status")
    assert s.status_code == 200
    proj = s.json()["default_project"]

    an = client.post("/api/analyze", data={"project_path": proj})
    assert an.status_code == 200 and an.json()["python_files"] >= 1

    gen = client.post("/api/generate-scripts", data={"project_path": proj, "entry_file": "main.py", "app_name": "DemoApp", "version": "1.0.0", "publisher": "QA"})
    assert gen.status_code == 200 and "[Setup]" in gen.json()["inno_script"]

    pkg = client.post("/api/package-portable", data={"project_path": proj, "app_name": "DemoApp", "version": "1.0.0"})
    assert pkg.status_code == 200 and len(pkg.json()["sha256"]) == 64
    print("WINPACK STUDIO TESTS PASSED")


if __name__ == "__main__":
    test_winpack()
