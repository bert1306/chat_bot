import asyncio
import json
import logging
import os
from typing import Any, Dict, Optional, Tuple, List

from aiogram import Bot, Dispatcher, F, types
from aiogram.types import ReplyKeyboardRemove, MenuButtonWebApp, WebAppInfo
from aiogram.filters import Command

from app.config import load_settings
from app.db import (
    init_db,
    insert_item,
    search_items,
    insert_source,
    insert_chunks,
    list_sources,
    load_chunks_for_source,
    search_chunks,
    get_source,
    get_latest_source,
    get_chunks_by_ids,
    count_files,
    count_sources,
    count_forwarded,
    count_items,
    insert_reminder,
    fetch_due_reminders,
    mark_reminder_sent,
)
from app.ingest import extract_info, guess_kind
from app.llm import LLMError, ollama_generate
from app.retrieval import build_context, format_citations
from app.sources import extract_text_from_file, chunk_text, is_supported_source, fetch_and_extract_url
from app.vector_store import VectorStore
from app.search import format_results
from app.bot_utils import parse_command_arg, split_long_text
from app.intent import is_help_request, is_question
from app.nlp_commands import parse_natural_command
from app.reminders import parse_relative_reminder
import re


def _extract_file_meta(message: types.Message) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}

    if message.document:
        doc = message.document
        meta = {
            "type": "document",
            "file_id": doc.file_id,
            "file_unique_id": doc.file_unique_id,
            "file_name": doc.file_name,
            "mime_type": doc.mime_type,
            "file_size": doc.file_size,
        }
    elif message.photo:
        photo = message.photo[-1]
        meta = {
            "type": "photo",
            "file_id": photo.file_id,
            "file_unique_id": photo.file_unique_id,
            "width": photo.width,
            "height": photo.height,
            "file_size": photo.file_size,
        }
    elif message.voice:
        v = message.voice
        meta = {
            "type": "voice",
            "file_id": v.file_id,
            "file_unique_id": v.file_unique_id,
            "duration": v.duration,
            "mime_type": v.mime_type,
            "file_size": v.file_size,
        }
    elif message.audio:
        a = message.audio
        meta = {
            "type": "audio",
            "file_id": a.file_id,
            "file_unique_id": a.file_unique_id,
            "duration": a.duration,
            "title": a.title,
            "performer": a.performer,
            "mime_type": a.mime_type,
            "file_size": a.file_size,
        }
    elif message.video:
        v = message.video
        meta = {
            "type": "video",
            "file_id": v.file_id,
            "file_unique_id": v.file_unique_id,
            "duration": v.duration,
            "width": v.width,
            "height": v.height,
            "mime_type": v.mime_type,
            "file_size": v.file_size,
        }

    return meta


async def _maybe_download_file(bot: Bot, meta: Dict[str, Any], files_dir: str) -> Optional[str]:
    if not meta:
        return None
    file_id = meta.get("file_id")
    if not file_id:
        return None

    file_info = await bot.get_file(file_id)
    os.makedirs(files_dir, exist_ok=True)
    fname = meta.get("file_name") or f"{meta.get('file_unique_id', 'file')}.{file_info.file_path.split('.')[-1]}"
    full_path = os.path.join(files_dir, fname)
    await bot.download_file(file_info.file_path, destination=full_path)
    return full_path


async def _download_document_for_source(bot: Bot, message: types.Message, sources_dir: str) -> Tuple[str, str]:
    doc = message.document
    if not doc:
        raise ValueError("No document in message")

    file_info = await bot.get_file(doc.file_id)
    os.makedirs(sources_dir, exist_ok=True)
    filename = doc.file_name or f"{doc.file_unique_id}"
    full_path = os.path.join(sources_dir, filename)
    await bot.download_file(file_info.file_path, destination=full_path)
    return full_path, filename


async def _send_long(message: types.Message, text: str) -> None:
    for part in split_long_text(text, limit=3800):
        await message.answer(part)


async def _summarize_source(
    *, db_path: str, source_id: int, model: str, base_url: str
) -> str:
    chunks = await load_chunks_for_source(db_path, source_id, limit=12)
    if not chunks:
        return "Нет текста для конспекта."
    context, used = build_context(chunks)
    system = (
        "Ты помощник-конспектолог. Пиши на русском. "
        "Используй ТОЛЬКО приведенные фрагменты. "
        "Дай краткий конспект (5-8 пунктов) и ключевые факты. "
        "После каждого утверждения ставь цитату вида [S1]."
    )
    prompt = f"Фрагменты источника:\n{context}\n\nСделай конспект."
    answer = await ollama_generate(model=model, prompt=prompt, system=system, base_url=base_url)
    citations = format_citations(used)
    return f"{answer}\n\nИсточники: {citations}"


def _file_brief(file_meta: Dict[str, Any]) -> str:
    if not file_meta:
        return ""
    name = file_meta.get("file_name") or file_meta.get("file_unique_id") or "файл"
    ftype = file_meta.get("type") or "file"
    size = file_meta.get("file_size")
    if size:
        size_kb = max(1, int(size / 1024))
        return f"{name} ({ftype}, ~{size_kb} KB)"
    return f"{name} ({ftype})"


async def _summarize_note(text: str, model: str, base_url: str) -> Optional[str]:
    if not text or len(text) < 400:
        return None
    snippet = text[:4000]
    system = (
        "Ты личный ассистент. Дай краткую выжимку в 2-4 пункта. "
        "Пиши по-русски, без лишних слов. Не упоминай, что ты модель."
    )
    prompt = f"Текст:\n{snippet}\n\nСделай выжимку:"
    try:
        return await ollama_generate(
            model=model,
            prompt=prompt,
            system=system,
            base_url=base_url,
        )
    except LLMError:
        return None


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()

    await init_db(settings.db_path)

    bot = Bot(token=settings.bot_token)
    if settings.mini_app_url:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Команды",
                    web_app=WebAppInfo(url=settings.mini_app_url),
                )
            )
        except Exception:
            pass
    vector_store = VectorStore(settings.embeddings_dir, settings.embeddings_model)
    dp = Dispatcher()
    pending_ask = {}
    last_intent = {}
    recent_sources: Dict[int, List[int]] = {}

    async def reminder_loop() -> None:
        while True:
            try:
                from datetime import datetime, timezone
                now_iso = datetime.now(timezone.utc).isoformat()
                due = await fetch_due_reminders(settings.db_path, now_iso, limit=10)
                for r in due:
                    await bot.send_message(r["chat_id"], f"Напоминание: {r['text']}")
                    await mark_reminder_sent(settings.db_path, r["id"])
            except Exception:
                pass
            await asyncio.sleep(15)

    @dp.message(Command("start"))
    async def cmd_start(message: types.Message) -> None:
        await message.answer(
            "Я сохраняю любую информацию и умею быстрый поиск. "
            "Отправь текст, ссылку, пересланное сообщение или файл. "
            "Можно писать обычными фразами: 'поиск ...', 'вопрос ...', 'обзор ...'. "
            "Источник: отправь файл или напиши 'источник <url>'.",
            reply_markup=ReplyKeyboardRemove(),
        )

    async def do_search(message: types.Message, query: str) -> None:
        rows = await search_items(settings.db_path, query, limit=10)
        await message.answer(format_results(rows))

    @dp.message(Command("search"))
    async def cmd_search(message: types.Message) -> None:
        query = parse_command_arg(message.text or "", "search")
        await do_search(message, query)

    async def do_sources(message: types.Message) -> None:
        rows = await list_sources(settings.db_path, message.chat.id, limit=10)
        if not rows:
            await message.answer("Пока нет источников.")
            return
        lines = []
        for r in rows:
            lines.append(f"#{r['id']} {r['name']} ({r['source_type']})")
        await message.answer("\n".join(lines))

    async def do_count_files(message: types.Message) -> None:
        files_count = await count_files(settings.db_path, message.chat.id)
        sources_count = await count_sources(settings.db_path, message.chat.id)
        await message.answer(f"Файлов в заметках: {files_count}. Источников: {sources_count}.")
        last_intent[message.chat.id] = "count_files"

    async def do_count_forwarded(message: types.Message) -> None:
        forwarded_count = await count_forwarded(settings.db_path, message.chat.id)
        await message.answer(f"Пересланных сообщений: {forwarded_count}.")
        last_intent[message.chat.id] = "count_forwarded"

    async def do_count_sources(message: types.Message) -> None:
        sources_count = await count_sources(settings.db_path, message.chat.id)
        await message.answer(f"Источников: {sources_count}.")
        last_intent[message.chat.id] = "count_sources"

    async def do_what_saved(message: types.Message) -> None:
        items_count = await count_items(settings.db_path, message.chat.id)
        files_count = await count_files(settings.db_path, message.chat.id)
        sources_count = await count_sources(settings.db_path, message.chat.id)
        forwarded_count = await count_forwarded(settings.db_path, message.chat.id)
        await message.answer(
            "Сейчас у меня есть:\n"
            f"- записей: {items_count}\n"
            f"- файлов: {files_count}\n"
            f"- источников: {sources_count}\n"
            f"- пересланных сообщений: {forwarded_count}"
        )
        last_intent[message.chat.id] = "what_saved"

    async def _get_scope_source_ids(chat_id: int) -> List[int]:
        if recent_sources.get(chat_id):
            return recent_sources.get(chat_id, [])[:3]
        rows = await list_sources(settings.db_path, chat_id, limit=3)
        return [r["id"] for r in rows]

    async def do_dump_text(message: types.Message, original: bool = False) -> None:
        ids = await _get_scope_source_ids(message.chat.id)
        if not ids:
            await message.answer("Нет источников для выгрузки.")
            return
        for sid in ids:
            src = await get_source(settings.db_path, sid)
            name = src.get("name") or f"#{sid}"
            await message.answer(f"Обрабатываю источник: {name}")
            if original:
                text_src = (src.get("text") or "").strip()
                if not text_src:
                    await message.answer(f"{name}: пустой текст.")
                    continue
                excerpt = text_src[:1500]
                await _send_long(message, f"Оригинал ({name}):\n{excerpt}")
            else:
                chunks = await load_chunks_for_source(settings.db_path, sid, limit=10)
                if not chunks:
                    await message.answer(f"{name}: нет текста для краткого вывода.")
                    continue
                context, used = build_context(chunks)
                # ограничим контекст
                context = context[:6000]
                system = (
                    "Ты помощник-аналитик. Пиши на русском. "
                    "Если текст небольшой и есть разделы/подтемы, дай суть каждого раздела отдельным абзацем. "
                    "Если текст большой и разделов нет, сделай агрегированный ответ одним абзацем. "
                    "В ответе должны быть факты и ключевая информация, на которую стоит обратить внимание. "
                    "Если есть цифры — сохрани их. "
                    "Каждое утверждение сопровождай цитатой [S1]."
                )
                prompt = f"Фрагменты:\n{context}\n\nСделай вывод на русском."
                try:
                    await message.answer("Анализирую, подождите…")
                    await bot.send_chat_action(message.chat.id, "typing")
                    answer = None
                    for _ in range(2):
                        try:
                            answer = await asyncio.wait_for(
                                ollama_generate(
                                    model=settings.ollama_model,
                                    prompt=prompt,
                                    system=system,
                                    base_url=settings.ollama_base_url,
                                    timeout_s=settings.ollama_timeout_s,
                                ),
                                timeout=settings.ollama_timeout_s,
                            )
                            if answer:
                                break
                        except LLMError:
                            continue
                        except asyncio.TimeoutError:
                            continue
                    if not answer:
                        raise LLMError("LLM не ответил на запрос.")
                    citations = format_citations(used)
                    await _send_long(message, f"{name}:\n{answer}\n\nИсточники: {citations}")
                except LLMError as exc:
                    msg = str(exc).strip() or "LLM не ответил на запрос."
                    # Фолбэк: короткий оригинал
                    text_src = (src.get("text") or "").strip()
                    if text_src:
                        excerpt = text_src[:1200]
                        await _send_long(message, f"{name}: ошибка LLM: {msg}\n\nКусок оригинала:\n{excerpt}")
                    else:
                        await message.answer(f"{name}: ошибка LLM: {msg}")
                except Exception:
                    await message.answer(f"{name}: не успел обработать источник. Попробуй позже.")

    @dp.message(Command("sources"))
    async def cmd_sources(message: types.Message) -> None:
        await do_sources(message)

    async def do_source_url(message: types.Message, url_arg: str) -> None:
        await message.answer("Скачиваю страницу и строю конспект...")
        try:
            text, meta = await fetch_and_extract_url(url_arg)
            chunks = chunk_text(text)
            source_id, created = await insert_source(
                settings.db_path,
                user_id=message.from_user.id,
                chat_id=message.chat.id,
                name=meta.get("title") or url_arg,
                source_type="url",
                text=text,
                meta=meta,
            )
            if created:
                chunk_ids = await insert_chunks(
                    settings.db_path,
                    source_id=source_id,
                    chunks=chunks,
                    meta=meta,
                )
                vector_store.add_chunks(
                    ids=[str(cid) for cid in chunk_ids],
                    texts=chunks,
                    metadatas=[
                        {
                            "source_id": source_id,
                            "chunk_index": idx + 1,
                            "source_name": meta.get("title") or url_arg,
                        }
                        for idx in range(len(chunks))
                    ],
                )
                summary = await _summarize_source(
                    db_path=settings.db_path,
                    source_id=source_id,
                    model=settings.ollama_model,
                    base_url=settings.ollama_base_url,
                )
                await _send_long(message, f"Источник сохранен: #{source_id} {meta.get('title') or url_arg}\n\n{summary}")
            recent_sources[message.chat.id] = [source_id]
        except Exception as exc:
            await message.answer(f"Ошибка обработки URL: {exc}")

    @dp.message(Command("source"))
    async def cmd_source(message: types.Message) -> None:
        url_arg = parse_command_arg(message.text or message.caption or "", "source")
        if url_arg.startswith("http://") or url_arg.startswith("https://"):
            await do_source_url(message, url_arg)
            return
        doc_msg = message
        if not doc_msg.document and message.reply_to_message and message.reply_to_message.document:
            doc_msg = message.reply_to_message

        if not doc_msg.document:
            await message.answer("Пришли файл с подписью /source <название> или ответь /source на сообщение с файлом.")
            return

        if not doc_msg.document.file_name or not is_supported_source(doc_msg.document.file_name):
            await message.answer("Поддерживаются PDF, DOCX, TXT, MD, HTML.")
            return

        source_name = parse_command_arg(message.caption or message.text or "", "source")
        if not source_name:
            source_name = doc_msg.document.file_name or "source"

        await message.answer("Сохраняю источник и строю конспект...")
        try:
            path, filename = await _download_document_for_source(bot, doc_msg, settings.sources_dir)
            text, meta = extract_text_from_file(path)
            chunks = chunk_text(text)
            source_id, created = await insert_source(
                settings.db_path,
                user_id=message.from_user.id,
                chat_id=message.chat.id,
                name=source_name,
                source_type=os.path.splitext(filename)[1].lower().lstrip("."),
                text=text,
                meta=meta,
            )
            if created:
                chunk_ids = await insert_chunks(
                    settings.db_path,
                    source_id=source_id,
                    chunks=chunks,
                    meta=meta,
                )
                vector_store.add_chunks(
                    ids=[str(cid) for cid in chunk_ids],
                    texts=chunks,
                    metadatas=[
                        {
                            "source_id": source_id,
                            "chunk_index": idx + 1,
                            "source_name": source_name,
                        }
                        for idx in range(len(chunks))
                    ],
                )
                summary = await _summarize_source(
                    db_path=settings.db_path,
                    source_id=source_id,
                    model=settings.ollama_model,
                    base_url=settings.ollama_base_url,
                )
                await _send_long(message, f"Источник сохранен: #{source_id} {source_name}\n\n{summary}")
            recent_sources[message.chat.id] = [source_id]
        except Exception as exc:
            await message.answer(f"Ошибка обработки источника: {exc}")

    async def do_ask(message: types.Message, query: str) -> None:
        if not query:
            pending_ask[message.chat.id] = True
            await message.answer("Напиши вопрос одним сообщением.")
            return
        # Если источников нет — отвечаем честно и предлагаем добавить.
        sources_count = await count_sources(settings.db_path, message.chat.id)
        if sources_count == 0:
            await message.answer(
                "Пока нет источников, поэтому не могу ответить точно. "
                "Добавь источник (файл или /source <url>) — и я отвечу с цитатами."
            )
            last_intent[message.chat.id] = "ask"
            return
        await message.answer("Анализирую, подождите…")
        await bot.send_chat_action(message.chat.id, "typing")
        fts_chunks = await search_chunks(settings.db_path, query, limit=4)
        vector_ids = vector_store.query(text=query, k=4)
        vec_chunks = await get_chunks_by_ids(
            settings.db_path, [int(i) for i in vector_ids if str(i).isdigit()]
        )
        seen = set()
        chunks = []
        for ch in fts_chunks + vec_chunks:
            cid = ch.get("id")
            if cid in seen:
                continue
            seen.add(cid)
            chunks.append(ch)
        if not chunks:
            await message.answer("В источниках ничего не нашел.")
            return
        context, used = build_context(chunks)
        system = (
            "Ты помощник-аналитик. Отвечай на русском. "
            "Используй ТОЛЬКО приведенные фрагменты. "
            "Если ответа нет в фрагментах, скажи 'Не найдено в источниках'. "
            "Если в тексте есть и процент, и абсолютное число — упомяни оба. "
            "Если есть только процент — скажи, что абсолютное число не указано в источнике. "
            "Каждое утверждение сопровождай цитатой [S1]."
        )
        prompt = f"Фрагменты:\n{context}\n\nВопрос: {query}\nОтвет:"
        try:
            answer = await ollama_generate(
                model=settings.ollama_model,
                prompt=prompt,
                system=system,
                base_url=settings.ollama_base_url,
                timeout_s=settings.ollama_timeout_s,
            )
        except LLMError as exc:
            await message.answer(f"Ошибка LLM: {exc}")
            return
        except Exception:
            await message.answer("Не успел ответить вовремя. Попробуй еще раз или сузить вопрос.")
            return
        citations = format_citations(used)
        await _send_long(message, f"{answer}\n\nИсточники: {citations}")
        last_intent[message.chat.id] = "ask"

    async def do_chat(message: types.Message, text: str) -> None:
        sources_count = await count_sources(settings.db_path, message.chat.id)
        if sources_count == 0:
            await message.answer(
                "Пока нет источников для обсуждения. Пришли файл или ссылку, "
                "или уточни, что именно обсудить."
            )
            return
        # Scope selection
        scope_ids: List[int] = []
        m = re.search(r"(источник|source)\s*#?(\d+)", text.lower())
        if m:
            scope_ids = [int(m.group(2))]
        elif "только последние" in text.lower() or "только последний" in text.lower():
            scope_ids = (recent_sources.get(message.chat.id) or [])[:3]
        elif "по всем данным" in text.lower() or "по всей базе" in text.lower():
            scope_ids = []
        elif recent_sources.get(message.chat.id) and (
            "по этим" in text.lower()
            or "этих" in text.lower()
            or "эти" in text.lower()
            or last_intent.get(message.chat.id) == "sources_added"
        ):
            scope_ids = (recent_sources.get(message.chat.id) or [])[:3]

        fts_chunks = await search_chunks(settings.db_path, text, limit=6)
        vector_ids = vector_store.query(text=text, k=8)
        vec_chunks = await get_chunks_by_ids(
            settings.db_path, [int(i) for i in vector_ids if str(i).isdigit()]
        )
        seen = set()
        chunks = []
        for ch in fts_chunks + vec_chunks:
            cid = ch.get("id")
            if cid in seen:
                continue
            if scope_ids and ch.get("source_id") not in scope_ids:
                continue
            seen.add(cid)
            chunks.append(ch)
        if not chunks:
            await message.answer("В данных нет ответа. Уточни вопрос или добавь новые источники.")
            return
        context, used = build_context(chunks)
        context = context[:8000]
        system = (
            "Ты персональный ассистент-друг. Отвечай на русском кратко и по делу. "
            "Используй ТОЛЬКО приведенные фрагменты. "
            "Если в фрагментах нет ответа, скажи, что не нашел, и задай 1 уточняющий вопрос. "
            "Если в тексте есть и процент, и абсолютное число — упомяни оба. "
            "Если есть только процент — скажи, что абсолютное число не указано в источнике. "
            "Каждое утверждение сопровождай цитатой [S1]."
        )
        prompt = f"Фрагменты:\n{context}\n\nСообщение пользователя: {text}\nОтвет:"
        try:
            await message.answer("Анализирую, подождите…")
            await bot.send_chat_action(message.chat.id, "typing")
            answer = await asyncio.wait_for(
                ollama_generate(
                    model=settings.ollama_model,
                    prompt=prompt,
                    system=system,
                    base_url=settings.ollama_base_url,
                    timeout_s=settings.ollama_timeout_s,
                ),
                timeout=settings.ollama_timeout_s,
            )
        except LLMError as exc:
            await message.answer(f"Ошибка LLM: {exc}")
            return
        except Exception:
            await message.answer("Не успел ответить вовремя. Попробуй еще раз или уточнить запрос.")
            return
        citations = format_citations(used)
        await _send_long(message, f"{answer}\n\nИсточники: {citations}")
        last_intent[message.chat.id] = "chat"

    @dp.message(Command("ask"))
    async def cmd_ask(message: types.Message) -> None:
        query = parse_command_arg(message.text or "", "ask")
        await do_ask(message, query)

    async def do_summary(message: types.Message, arg: str) -> None:
        if arg.isdigit():
            source_id = int(arg)
            source = await get_source(settings.db_path, source_id)
        else:
            source = await get_latest_source(settings.db_path, message.chat.id)
            source_id = source.get("id", 0)

        if not source_id:
            await message.answer("Нет источников для конспекта.")
            return

        try:
            summary = await _summarize_source(
                db_path=settings.db_path,
                source_id=source_id,
                model=settings.ollama_model,
                base_url=settings.ollama_base_url,
            )
            await _send_long(message, f"Конспект по источнику #{source_id}:\n\n{summary}")
        except LLMError as exc:
            await message.answer(f"Ошибка LLM: {exc}")

    @dp.message(Command("summary"))
    async def cmd_summary(message: types.Message) -> None:
        arg = parse_command_arg(message.text or "", "summary")
        await do_summary(message, arg)

    async def do_review(message: types.Message, query: str) -> None:
        if not query:
            await message.answer("Напиши тему: /review <тема>")
            return
        fts_chunks = await search_chunks(settings.db_path, query, limit=5)
        vector_ids = vector_store.query(text=query, k=5)
        vec_chunks = await get_chunks_by_ids(
            settings.db_path, [int(i) for i in vector_ids if str(i).isdigit()]
        )
        seen = set()
        chunks = []
        for ch in fts_chunks + vec_chunks:
            cid = ch.get("id")
            if cid in seen:
                continue
            seen.add(cid)
            chunks.append(ch)
        if not chunks:
            await message.answer("В источниках ничего не нашел.")
            return
        context, used = build_context(chunks)
        system = (
            "Ты помощник-обозреватель. Пиши на русском. "
            "Используй ТОЛЬКО приведенные фрагменты. "
            "Сделай тематический обзор на 5-8 пунктов. "
            "Каждое утверждение сопровождай цитатой [S1]."
        )
        prompt = f"Фрагменты:\n{context}\n\nТема: {query}\nОбзор:"
        try:
            answer = await ollama_generate(
                model=settings.ollama_model,
                prompt=prompt,
                system=system,
                base_url=settings.ollama_base_url,
            )
        except LLMError as exc:
            await message.answer(f"Ошибка LLM: {exc}")
            return
        citations = format_citations(used)
        await _send_long(message, f"{answer}\n\nИсточники: {citations}")

    @dp.message(Command("review"))
    async def cmd_review(message: types.Message) -> None:
        query = parse_command_arg(message.text or "", "review")
        await do_review(message, query)

    @dp.message(F.web_app_data)
    async def cmd_web_app_data(message: types.Message) -> None:
        data = message.web_app_data.data or ""
        try:
            payload = json.loads(data)
            cmd = (payload.get("cmd") or "").strip()
            text = (payload.get("text") or "").strip()
        except Exception:
            cmd = ""
            text = data.strip()

        if cmd == "search":
            await do_search(message, text)
        elif cmd == "ask":
            await do_ask(message, text)
        elif cmd == "summary":
            await do_summary(message, text)
        elif cmd == "review":
            await do_review(message, text)
        elif cmd == "sources":
            await do_sources(message)
        elif cmd == "count_files":
            await do_count_files(message)
        elif cmd == "count_forwarded":
            await do_count_forwarded(message)
        elif cmd == "count_sources":
            await do_count_sources(message)
        elif cmd == "what_saved":
            await do_what_saved(message)
        elif cmd == "dump_text":
            await do_dump_text(message, original=False)
        elif cmd == "dump_original":
            await do_dump_text(message, original=True)
        else:
            await message.answer("Не понял команду из мини-приложения.")

    @dp.message(F.text | F.caption | F.document | F.photo | F.voice | F.audio | F.video)
    async def handle_any(message: types.Message) -> None:
        text = message.text or message.caption or ""
        kind = guess_kind(text)
        urls, tags = extract_info(text)
        file_meta = _extract_file_meta(message)

        raw_json: Dict[str, Any] = {}
        try:
            raw_json = message.model_dump(mode="json")
        except Exception:
            try:
                raw_json = json.loads(message.model_dump_json())
            except Exception:
                raw_json = {}

        if settings.download_files and file_meta:
            try:
                saved_path = await _maybe_download_file(bot, file_meta, settings.files_dir)
                if saved_path:
                    file_meta["saved_path"] = saved_path
            except Exception as e:
                file_meta["download_error"] = str(e)

        await insert_item(
            settings.db_path,
            user_id=message.from_user.id,
            chat_id=message.chat.id,
            msg_id=message.message_id,
            kind=kind,
            text=text,
            tags=tags,
            urls=urls,
            file_meta=file_meta,
            raw_json=raw_json,
        )

        # Напоминания (естественный язык)
        if text and text.lower().startswith("напомни"):
            reminder = parse_relative_reminder(text)
            if reminder:
                due_at, r_text = reminder
                await insert_reminder(
                    settings.db_path,
                    user_id=message.from_user.id,
                    chat_id=message.chat.id,
                    text=r_text,
                    due_at=due_at.isoformat(),
                )
                await message.answer(f"Ок. Напомню через несколько минут: {r_text}")
                return

        # Авто-ингест ссылок как источников
        if urls:
            await message.answer("Собираю информацию из ссылок, подождите…")
            await bot.send_chat_action(message.chat.id, "typing")
            new_sources = []
            already = 0
            for url in urls[:5]:
                try:
                    text_url, meta = await fetch_and_extract_url(url)
                    chunks = chunk_text(text_url)
                    source_id, created = await insert_source(
                        settings.db_path,
                        user_id=message.from_user.id,
                        chat_id=message.chat.id,
                        name=meta.get("title") or url,
                        source_type="url",
                        text=text_url,
                        meta=meta,
                    )
                    if created:
                        chunk_ids = await insert_chunks(
                            settings.db_path,
                            source_id=source_id,
                            chunks=chunks,
                            meta=meta,
                        )
                        vector_store.add_chunks(
                            ids=[str(cid) for cid in chunk_ids],
                            texts=chunks,
                            metadatas=[
                                {
                                    "source_id": source_id,
                                    "chunk_index": idx + 1,
                                    "source_name": meta.get("title") or url,
                                }
                                for idx in range(len(chunks))
                            ],
                        )
                        new_sources.append(source_id)
                    else:
                        already += 1
                except Exception:
                    continue
            if new_sources:
                recent = recent_sources.get(message.chat.id, [])
                recent_sources[message.chat.id] = (new_sources + recent)[:3]
                last_intent[message.chat.id] = "sources_added"
                msg = "Готово. Можем обсуждать эти материалы."
                if already:
                    msg += f" Уже были обработаны: {already}."
                await message.answer(msg)
                return
            if already:
                await message.answer(f"Эти ссылки уже были обработаны: {already}.")
                return

        # Авто-ингест поддерживаемых документов как источников
        if message.document and message.document.file_name and is_supported_source(message.document.file_name):
            try:
                path, filename = await _download_document_for_source(bot, message, settings.sources_dir)
                text_doc, meta = extract_text_from_file(path)
                chunks = chunk_text(text_doc)
                source_id, created = await insert_source(
                    settings.db_path,
                    user_id=message.from_user.id,
                    chat_id=message.chat.id,
                    name=message.document.file_name,
                    source_type=os.path.splitext(filename)[1].lower().lstrip("."),
                    text=text_doc,
                    meta=meta,
                )
                if created:
                    chunk_ids = await insert_chunks(
                        settings.db_path,
                        source_id=source_id,
                        chunks=chunks,
                        meta=meta,
                    )
                    vector_store.add_chunks(
                        ids=[str(cid) for cid in chunk_ids],
                        texts=chunks,
                        metadatas=[
                            {
                                "source_id": source_id,
                                "chunk_index": idx + 1,
                                "source_name": message.document.file_name,
                            }
                            for idx in range(len(chunks))
                        ],
                    )
                recent = recent_sources.get(message.chat.id, [])
                recent_sources[message.chat.id] = ([source_id] + recent)[:3]
                if created:
                    summary = await _summarize_source(
                        db_path=settings.db_path,
                        source_id=source_id,
                        model=settings.ollama_model,
                        base_url=settings.ollama_base_url,
                    )
                    await _send_long(message, f"Источник сохранен: #{source_id} {message.document.file_name}\n\n{summary}")
                else:
                    await message.answer("Этот файл уже был обработан. Можем обсуждать его.")
                return
            except Exception as exc:
                await message.answer(f"Ошибка обработки источника: {exc}")
                return

        if text and not text.startswith("/"):
            if pending_ask.pop(message.chat.id, False):
                nat = parse_natural_command(text)
                if nat:
                    cmd, arg = nat
                    if cmd == "count_files":
                        await do_count_files(message)
                        return
                    if cmd == "count_forwarded":
                        await do_count_forwarded(message)
                        return
                    if cmd == "count_sources":
                        await do_count_sources(message)
                        return
                    if cmd == "what_saved":
                        await do_what_saved(message)
                        return
                    if cmd == "dump_text":
                        await do_dump_text(message, original=False)
                        return
                    if cmd == "dump_original":
                        await do_dump_text(message, original=True)
                        return
                await do_ask(message, text)
                return
            nat = parse_natural_command(text)
            if nat:
                cmd, arg = nat
                if cmd == "search":
                    await do_search(message, arg)
                    return
                if cmd == "ask":
                    await do_ask(message, arg)
                    return
                if cmd == "summary":
                    await do_summary(message, arg)
                    return
                if cmd == "review":
                    await do_review(message, arg)
                    return
                if cmd == "sources":
                    await do_sources(message)
                    return
                if cmd == "source_url":
                    await do_source_url(message, arg)
                    return
                if cmd == "count_files":
                    await do_count_files(message)
                    return
                if cmd == "count_forwarded":
                    await do_count_forwarded(message)
                    return
                if cmd == "count_sources":
                    await do_count_sources(message)
                    return
                if cmd == "what_saved":
                    await do_what_saved(message)
                    return
                if cmd == "dump_text":
                    await do_dump_text(message, original=False)
                    return
                if cmd == "dump_original":
                    await do_dump_text(message, original=True)
                    return
                if cmd == "chat_recent":
                    await do_chat(message, text)
                    return

            last = last_intent.get(message.chat.id)
            if last in {"count_files", "count_forwarded", "count_sources", "ask"} and text.lower().startswith("а "):
                nat = parse_natural_command(text)
                if nat:
                    cmd, arg = nat
                    if cmd == "count_files":
                        await do_count_files(message)
                        return
                    if cmd == "count_forwarded":
                        await do_count_forwarded(message)
                        return
                    if cmd == "count_sources":
                        await do_count_sources(message)
                        return
                    if cmd == "what_saved":
                        await do_what_saved(message)
                        return
                    if cmd == "dump_text":
                        await do_dump_text(message, original=False)
                        return
                    if cmd == "dump_original":
                        await do_dump_text(message, original=True)
                        return
                if last == "ask":
                    await do_ask(message, text)
                    return
            if last in {"count_files", "count_forwarded", "count_sources"}:
                if "файл" in text.lower():
                    await do_count_files(message)
                    return
                if "переслан" in text.lower():
                    await do_count_forwarded(message)
                    return
                if "источник" in text.lower():
                    await do_count_sources(message)
                    return

            if recent_sources.get(message.chat.id):
                await do_chat(message, text)
                return

        if is_help_request(text):
            await message.answer(
                "Я могу сохранять любую информацию, быстро искать, работать с источниками и отвечать с цитатами.\n"
                "Команды: /search, /source, /ask, /summary, /review."
            )
            return

        if settings.silent_mode and not recent_sources.get(message.chat.id) and not is_question(text):
            return

        if is_question(text) and text:
            nat = parse_natural_command(text)
            if nat:
                cmd, arg = nat
                if cmd == "count_files":
                    await do_count_files(message)
                    return
                if cmd == "count_forwarded":
                    await do_count_forwarded(message)
                    return
                if cmd == "count_sources":
                    await do_count_sources(message)
                    return
                if cmd == "what_saved":
                    await do_what_saved(message)
                    return
                if cmd == "dump_text":
                    await do_dump_text(message, original=False)
                    return
                if cmd == "dump_original":
                    await do_dump_text(message, original=True)
                    return
            await do_chat(message, text)
            return

        # поддержка цепочки вопросов
        if last_intent.get(message.chat.id) in {"chat", "ask"} and text:
            await do_chat(message, text)
            return

        if not recent_sources.get(message.chat.id):
            summary = await _summarize_note(text, settings.ollama_model, settings.ollama_base_url)
            if summary:
                await _send_long(message, f"Кратко:\n{summary}")
                return

        if file_meta:
            brief = _file_brief(file_meta)
            if brief:
                await message.answer(f"Принято: {brief}. Если нужно — скажи, что сделать с файлом.")
                return

        if urls:
            await message.answer(f"Отметил ссылки: {', '.join(urls[:3])}")
            return

        if tags:
            await message.answer(f"Отметил теги: {', '.join(tags[:5])}")
            return

        await do_chat(message, text)

    asyncio.create_task(reminder_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
