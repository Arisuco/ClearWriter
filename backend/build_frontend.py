"""Keep the Windows launcher's frontend bundle current."""
from pathlib import Path
import subprocess


def build():
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    index = frontend / "dist/index.html"
    timestamp = index.stat().st_mtime_ns if index.exists() else 0
    install = not (frontend / "node_modules/.bin/vite.cmd").exists() or any(
        file.stat().st_mtime_ns > timestamp for file in frontend.glob("package*.json")
    )
    if install:
        subprocess.run(["npm.cmd", "ci"], cwd=frontend, check=True)
    sources = ("*.tsx", "*.ts", "*.css", "*.html", "public/**/*")
    if install or not timestamp or any(
        file.is_file() and file.stat().st_mtime_ns > timestamp
        for pattern in sources for file in frontend.glob(pattern)
    ):
        subprocess.run(["npm.cmd", "run", "build"], cwd=frontend, check=True)


if __name__ == "__main__":
    build()
