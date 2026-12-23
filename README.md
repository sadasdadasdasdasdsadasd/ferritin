# Запуск «Ферритина»

Установите [Python 3.12](https://www.python.org/downloads/) и распакуйте ZIP в отдельную папку. При первом запуске нужен интернет для установки зависимостей.

## Windows

Откройте папку проекта и дважды щёлкните по `START_WINDOWS.bat`.

## macOS и Linux

В терминале перейдите в папку проекта и выполните `sh start.sh`.

## Как открыть и остановить приложение

Если браузер не открылся автоматически, перейдите на [http://127.0.0.1:8765](http://127.0.0.1:8765/). Оставьте окно терминала открытым. Для остановки нажмите `Ctrl+C` в этом окне.

## Запуск с локальной моделью (по желанию)

1. Установите и запустите [Ollama](https://ollama.com/download).
2. В Windows откройте `SETUP_LLM_WINDOWS.bat`. На macOS и Linux выполните `sh setup_llm.sh` в папке проекта.
3. Выберите модель и дождитесь окончания загрузки.
4. Запустите «Ферритин» и нажмите «Анализ с LLM».

## Docker

Запустите Docker Desktop (Linux containers). Откройте `START_DOCKER_WINDOWS.bat`: 1 — без LLM, 2 — с Qwen 2.5 1.5B.

Из терминала без LLM:

```sh
docker compose up -d --build --wait ferritin
```

С Ollama:

```sh
docker compose --profile llm up -d --build --wait
docker compose --profile llm exec -T ollama ollama pull qwen2.5:1.5b
```

Откройте http://127.0.0.1:8765/. Для остановки запустите `STOP_DOCKER_WINDOWS.bat` или `docker compose --profile llm down`. При первом запуске нужен интернет. Не добавляйте `-v`, чтобы сохранить проекты и модели.
