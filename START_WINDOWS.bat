@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto check
py -3.12 -m venv .venv
if exist ".venv\Scripts\python.exe" goto check
python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
:check
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,pymupdf,docx,python_multipart,jsonschema,pydantic" >nul 2>&1
if not errorlevel 1 goto run
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
:run
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Check Python 3.12 and the internet connection for the first install.
echo For offline viewing, open examples\showcase.html in a browser.
pause
exit /b 1
