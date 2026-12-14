"""Telegram front end for the Bclear Cosmetics bot.

Two ways to run it, chosen automatically:

* Polling (default): the bot asks Telegram for new messages. Works on your laptop, in Colab, or on
  any machine that stays on. No public address needed.
* Webhook: if WEBHOOK_BASE_URL (or Render's RENDER_EXTERNAL_URL) is set, Telegram sends each message
  to this server. This is what a free web host needs, because the host can wake the sleeping
  service when a message arrives.

Run:  python app.py
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass

from fastapi import FastAPI, HTTPException, Request
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import chatbot
from messages import WELCOME

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bclear.app")

SORRY = "حصل خطأ مؤقت عندنا، حاولي مرة تانية بعد قليل 🙏\nSorry, something went wrong. Please try again in a moment."


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chatbot.reset_session(update.effective_chat.id)
    await update.message.reply_text(WELCOME)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    try:
        # The model call blocks, so it runs in a thread and the server stays responsive.
        reply = await asyncio.to_thread(chatbot.handle_message, chat_id, update.message.text)
    except Exception:
        log.exception("failed to answer a message")  # details stay in the server log, not in the chat
        reply = SORRY
    await update.message.reply_text(reply)


def build_application(token):
    application = Application.builder().token(token).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return application


BASE_URL = (os.environ.get("WEBHOOK_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
SECRET = os.environ.get("WEBHOOK_SECRET", "")
application = build_application(os.environ.get("TELEGRAM_TOKEN", "missing-token"))


@asynccontextmanager
async def lifespan(_app):
    await application.initialize()
    await application.start()
    target = f"{BASE_URL}/webhook"
    if (await application.bot.get_webhook_info()).url != target:
        await application.bot.set_webhook(url=target, secret_token=SECRET or None)
        log.info("webhook set")
    yield
    await application.stop()
    await application.shutdown()


api = FastAPI(lifespan=lifespan)


@api.get("/")
async def health():
    return {"status": "ok"}


@api.post("/webhook")
async def webhook(request: Request):
    if SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
        raise HTTPException(status_code=403)
    update = Update.de_json(await request.json(), application.bot)
    await application.update_queue.put(update)  # answer Telegram at once; the handler runs in the background
    return {"ok": True}


if __name__ == "__main__":
    if not os.environ.get("TELEGRAM_TOKEN"):
        raise SystemExit("TELEGRAM_TOKEN is not set. Create a token with @BotFather and set it as an environment variable.")
    if not os.environ.get("GROQ_API_KEY"):
        raise SystemExit("GROQ_API_KEY is not set. Create a key at console.groq.com and set it as an environment variable.")
    if BASE_URL:
        import uvicorn

        uvicorn.run(api, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
    else:
        log.info("polling mode: press Ctrl+C to stop")
        application.run_polling(drop_pending_updates=True)
