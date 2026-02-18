# Telegram Personal Secretary Bot (MVP)
[![tests](https://github.com/bert1306/chat_bot/actions/workflows/ci.yml/badge.svg)](https://github.com/bert1306/chat_bot/actions/workflows/ci.yml)

Локальный Telegram-бот, который принимает любую неструктурированную информацию, сохраняет ее и обеспечивает быстрый поиск.

## Что умеет (MVP)
- Принимать текст, пересылки, ссылки, файлы
- Автоматически извлекать ссылки и теги (#tag)
- Сохранять все в SQLite + FTS5
- Быстрый поиск по команде `/search`
- Источники как в NotebookLM (PDF/DOCX/TXT/HTML)
- Grounded Q&A с цитатами
- Конспект по каждому источнику
- Тематические обзоры по нескольким источникам
- Семантический поиск по источникам (эмбеддинги)

## Запуск
1. Создать бота у @BotFather и получить токен.
2. Создать файл `.env` по примеру:

```bash
cp .env.example .env
```

3. Установить зависимости и запустить:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.bot
```

4. Для функций NotebookLM нужен Ollama:

```bash
ollama pull llama3.1:8b
ollama serve
```

## Команды
- `/start` — краткая справка
- `/search <запрос>` — поиск по сохраненным данным
- `/source` — добавить источник (отправь файл с подписью `/source <название>`)
- `/source <url>` — добавить источник по ссылке
- `/sources` — список последних источников
- `/ask <вопрос>` — вопрос по источникам с цитатами
- `/summary [id]` — конспект по источнику (id — опционально)
- `/review <тема>` — тематический обзор по источникам

## Примечания
- Файлы по умолчанию не скачиваются (`DOWNLOAD_FILES=0`).
- Если включить `DOWNLOAD_FILES=1`, файлы будут сохраняться в `FILES_DIR`.
- Для NotebookLM-функций нужен локальный Ollama. Модель задается `OLLAMA_MODEL` (по умолчанию `llama3.1:8b`).
- Для семантического поиска используются эмбеддинги `sentence-transformers` (по умолчанию `all-MiniLM-L6-v2`).
