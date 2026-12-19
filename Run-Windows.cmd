@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto fail
)
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto fail
.venv\Scripts\python.exe local_run.py %* || goto fail
echo Finished. Check the JSON output in this folder.
if not defined AGENT_NONINTERACTIVE pause
exit /b 0
:fail
echo Check the messages above. If JSON was saved, review each record's warnings.
if not defined AGENT_NONINTERACTIVE pause
exit /b 1
