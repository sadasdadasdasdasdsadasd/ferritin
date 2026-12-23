@echo off
cd /d "%~dp0"
docker compose --profile llm down
if errorlevel 1 pause
