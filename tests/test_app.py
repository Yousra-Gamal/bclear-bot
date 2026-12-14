import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

import app
import chatbot

UPDATE = {"update_id": 1, "message": {"message_id": 1, "date": 0, "chat": {"id": 5, "type": "private"}, "text": "hi"}}


def fake_update(text="hi", chat_id=5):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(effective_chat=SimpleNamespace(id=chat_id), message=message)


def fake_context():
    return SimpleNamespace(bot=SimpleNamespace(send_chat_action=AsyncMock()))


def test_text_message_is_answered_through_the_bot_logic(monkeypatch):
    seen = {}

    def handle(user_id, text):
        seen["args"] = (user_id, text)
        return "reply"

    monkeypatch.setattr(chatbot, "handle_message", handle)
    update, context = fake_update("سلام"), fake_context()
    asyncio.run(app.on_text(update, context))
    assert seen["args"] == (5, "سلام")
    update.message.reply_text.assert_awaited_once_with("reply")
    context.bot.send_chat_action.assert_awaited_once()


def test_an_error_gives_a_friendly_message_and_no_details(monkeypatch):
    def boom(user_id, text):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(chatbot, "handle_message", boom)
    update = fake_update()
    asyncio.run(app.on_text(update, fake_context()))
    sent = update.message.reply_text.await_args.args[0]
    assert sent == app.SORRY and "secret" not in sent


def test_start_sends_the_welcome_and_resets_the_chat(monkeypatch):
    chatbot._session(5)["order"] = {"items": []}
    update = fake_update("/start")
    asyncio.run(app.start(update, fake_context()))
    update.message.reply_text.assert_awaited_once_with(app.WELCOME)
    assert chatbot._session(5)["order"] is None


def test_webhook_rejects_a_wrong_secret_and_queues_a_right_one(monkeypatch):
    monkeypatch.setattr(app, "SECRET", "s3cret")
    client = TestClient(app.api)  # no `with`: the Telegram connection in the startup step is skipped
    assert client.get("/").json() == {"status": "ok"}
    assert client.post("/webhook", json=UPDATE).status_code == 403
    assert client.post("/webhook", json=UPDATE, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}).status_code == 403
    before = app.application.update_queue.qsize()
    ok = client.post("/webhook", json=UPDATE, headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})
    assert ok.status_code == 200
    assert app.application.update_queue.qsize() == before + 1
