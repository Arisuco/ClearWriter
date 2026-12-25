@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv || exit /b 1
)
.venv\Scripts\python.exe -c "import google_auth_oauthlib, win32crypt, argon2, docx, fastapi, sqlalchemy, uvicorn" 2>nul || (
  .venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
)
if not exist frontend\dist\index.html (
  call npm.cmd ci --prefix frontend || exit /b 1
  call npm.cmd run build --prefix frontend || exit /b 1
)
.venv\Scripts\python.exe -m backend.serve
