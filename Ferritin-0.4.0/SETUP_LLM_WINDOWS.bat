@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "RC=1"
set "OLDCP="
for /f "tokens=2 delims=:" %%P in ('chcp') do set "OLDCP=%%P"
chcp 65001 >nul
set "OLLAMA_HOST=127.0.0.1:11434"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "CHOOSER=%SystemRoot%\System32\choice.exe"
set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if exist "%OLLAMA_EXE%" goto check
for %%F in (ollama.exe) do set "OLLAMA_EXE=%%~$PATH:F"
if defined OLLAMA_EXE goto check
echo Команда ollama не найдена. Установите Ollama с официального сайта:
echo https://ollama.com/download
echo После установки запустите Ollama и снова откройте SETUP_LLM_WINDOWS.bat.
goto end

:check
if not exist "%PS%" goto missing
if not exist "%CHOOSER%" goto missing
echo Проверяю локальный сервер Ollama на 127.0.0.1:11434 ...
call :probe
if not errorlevel 1 goto model
echo Ollama не отвечает. Сначала проверьте, не запускается ли приложение Ollama.
"%CHOOSER%" /c 12 /n /m "1 - запустить ollama serve в новом окне. 2 - выйти. "
if errorlevel 2 goto cancel
if not errorlevel 1 goto cancel
start "Ollama - local server" "%OLLAMA_EXE%" serve
if errorlevel 1 goto unavailable
echo Оставьте новое окно сервера открытым.
set "ATTEMPTS=10"
:retry
"%SystemRoot%\System32\timeout.exe" /t 1 /nobreak >nul
call :probe
if not errorlevel 1 goto model
set /a ATTEMPTS-=1 >nul
if %ATTEMPTS% GTR 0 goto retry
goto unavailable

:model
echo.
echo Сервер доступен. Выберите модель.
echo 1. qwen2.5:7b      около 4,7 ГБ на диске, по умолчанию
echo 2. qwen2.5:1.5b    около 1 ГБ на диске, для менее мощного компьютера
"%PS%" -NoLogo -NoProfile -Command "$a = Read-Host 'Введите 1 или 2 и нажмите Enter. Только Enter выбирает 1. Для выхода введите 0'; if ($a -eq '2') { exit 2 }; if ($a -eq '1' -or $a -eq '') { exit 0 }; exit 1"
if errorlevel 3 goto cancel
if errorlevel 2 goto small
if errorlevel 1 goto cancel
set "MODEL=qwen2.5:7b"
goto verify

:small
set "MODEL=qwen2.5:1.5b"
:verify
"%OLLAMA_EXE%" show "%MODEL%" >nul 2>&1
if not errorlevel 1 goto installed
echo.
echo Для загрузки %MODEL% требуется интернет.
"%CHOOSER%" /c 12 /n /m "Скачать эту модель? 1 - да, скачать. 2 - нет, выйти. "
if errorlevel 2 goto cancel
if not errorlevel 1 goto cancel
"%OLLAMA_EXE%" pull "%MODEL%"
if errorlevel 1 goto failed
"%OLLAMA_EXE%" show "%MODEL%" >nul 2>&1
if errorlevel 1 goto failed
goto ready

:installed
echo Модель %MODEL% уже установлена.
:ready
echo.
echo Всё готово. Откройте START_WINDOWS.bat в папке проекта.
echo В разделе «Анализ с LLM» выберите %MODEL% и нажмите «Проба на примере».
echo Появится отдельный учебный проект. Сверьте его карточки с исходным PDF.
set "RC=0"
goto end

:missing
echo Для настройки нужны встроенные Windows PowerShell и choice.exe.
echo Инструкции для ручной установки находятся в docs\INSTALL_LLM.md.
goto end
:unavailable
echo Сервер Ollama не отвечает. Проверьте порт 11434 и повторите запуск.
goto end
:failed
echo Не удалось установить или проверить модель. Проверьте сеть, место на диске и сервер.
goto end
:cancel
echo Выход без загрузки.
set "RC=0"
:end
echo.
pause
if defined OLDCP chcp %OLDCP% >nul
exit /b %RC%

:probe
"%PS%" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; try { $r=[Net.WebRequest]::Create('http://127.0.0.1:11434/api/tags'); $r.Proxy=$null; $r.AllowAutoRedirect=$false; $r.Timeout=3000; $r.ReadWriteTimeout=3000; $response=$r.GetResponse(); if ([int]$response.StatusCode -ne 200) { exit 1 }; $s=[System.IO.StreamReader]::new($response.GetResponseStream()); $x=ConvertFrom-Json -InputObject ($s.ReadToEnd()); if ($x.models -is [array]) { exit 0 }; exit 1 } catch { exit 1 } finally { if ($s) { $s.Dispose() }; if ($response) { $response.Dispose() } }"
if errorlevel 1 exit /b 1
exit /b 0
