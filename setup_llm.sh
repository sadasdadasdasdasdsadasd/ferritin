#!/bin/sh
# Optional local-model setup. The app itself is started separately.
set -eu
export OLLAMA_HOST=127.0.0.1:11434

if ! command -v ollama >/dev/null 2>&1; then
    printf '%s\n' 'Команда ollama не найдена. Установите Ollama с официального сайта:' \
        'https://ollama.com/download' \
        'Откройте новый терминал в папке проекта и снова выполните sh setup_llm.sh.'
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Для проверки сервера и запуска проекта нужен Python 3. Рекомендуется Python 3.12.'
    exit 1
fi

server_ready() {
    python3 - <<'PY'
import http.client
import json

connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=3)
try:
    connection.request("GET", "/api/tags")
    response = connection.getresponse()
    if response.status != 200:
        raise SystemExit(1)
    data = json.loads(response.read(1024 * 1024))
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise SystemExit(1)
except (OSError, http.client.HTTPException, ValueError, RecursionError):
    raise SystemExit(1)
finally:
    connection.close()
PY
}

if ! server_ready; then
    printf '%s\n' 'Ollama не отвечает на 127.0.0.1:11434.' \
        'Откройте Ollama или выполните в другом терминале следующую команду:' \
        'OLLAMA_HOST=127.0.0.1:11434 ollama serve' \
        'Оставьте тот терминал открытым. Когда сервер запустится, нажмите Enter здесь.' \
        'Чтобы выйти, введите 0 и нажмите Enter.'
    IFS= read -r reply || exit 0
    [ -z "$reply" ] || exit 0
    if ! server_ready; then
        echo 'Сервер по-прежнему недоступен. Проверьте порт 11434 и повторите запуск.'
        exit 1
    fi
fi

printf '%s\n' 'Ollama работает. Выберите модель.' \
    '1. qwen2.5:7b     ~4,7 ГБ на диске, по умолчанию' \
    '2. qwen2.5:1.5b   ~1 ГБ на диске, для менее мощного компьютера'
printf 'Введите 1 или 2, затем нажмите Enter. Для выхода введите 0: '
IFS= read -r choice || exit 0
case "$choice" in
    ''|1) model='qwen2.5:7b' ;;
    2) model='qwen2.5:1.5b' ;;
    *) echo 'Выход без загрузки.'; exit 0 ;;
esac

if ollama show "$model" >/dev/null 2>&1; then
    printf 'Модель %s уже установлена.\n' "$model"
else
    printf 'Разрешаете скачать %s из интернета? Только 1 означает согласие. Enter отменяет загрузку: ' "$model"
    IFS= read -r consent || exit 0
    if [ "$consent" != 1 ]; then
        echo 'Загрузка отменена.'
        exit 0
    fi
    if ! ollama pull "$model" || ! ollama show "$model" >/dev/null 2>&1; then
        echo 'Не удалось установить или проверить модель. Проверьте сеть, место на диске и сервер.'
        exit 1
    fi
fi

printf '%s\n' 'Запустите приложение командой sh start.sh.' \
    "В разделе «Анализ с LLM» выберите $model и нажмите «Проба на примере»." \
    'Появится отдельный учебный проект. Сверьте его карточки с исходным PDF.'
