import os
import pytest
from aiogram import Bot


@pytest.mark.skipif(os.getenv("RUN_E2E_TESTS") != "1", reason="Set RUN_E2E_TESTS=1")
@pytest.mark.asyncio
async def test_telegram_api_send_message():
    token = os.getenv("BOT_TOKEN")
    chat_id = os.getenv("TEST_CHAT_ID")
    assert token, "BOT_TOKEN required"
    assert chat_id, "TEST_CHAT_ID required"

    bot = Bot(token=token)
    msg = await bot.send_message(chat_id=chat_id, text="e2e test ping")
    assert msg.message_id
    await bot.delete_message(chat_id=chat_id, message_id=msg.message_id)
