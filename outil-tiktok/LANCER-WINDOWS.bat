@echo off
cd /d "%~dp0"
where uv >nul 2>nul || (
  echo Premiere fois : installation, patiente quelques minutes...
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
uv run preparer.py
pause
