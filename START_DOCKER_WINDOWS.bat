@echo off
setlocal
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop with Linux containers and try again.
  pause
  exit /b 1
)
echo 1. Ferritin (rules only)
echo 2. Ferritin + local Qwen 2.5 1.5B
choice /c 12 /n /m "Choose 1 or 2: "
if errorlevel 2 goto llm
docker compose up -d --build --wait ferritin
if errorlevel 1 goto failed
goto ready
:llm
docker compose --profile llm up -d --build --wait
if errorlevel 1 goto failed
docker compose --profile llm exec -T ollama ollama pull qwen2.5:1.5b
if errorlevel 1 goto failed
:ready
start "" "http://127.0.0.1:8765/"
exit /b 0
:failed
echo Docker startup or model download failed. Check Docker Desktop and docker compose logs.
pause
exit /b 1
