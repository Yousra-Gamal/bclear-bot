# Bclear Telegram Order Bot (Genix)

A Telegram bot, in Sudanese Arabic and English, that answers customer questions and takes orders for a cosmetics store. It was built as the capstone of the GDG UofK Generative AI Bootcamp.

This is an educational project. It is not affiliated with Bclear Cosmetics.

## What it does

- Answers questions about products, prices and policies, using only the store data.
- Takes orders in normal chat. It collects name, phone, address and products, even when the customer sends them in separate messages.
- Checks the phone number, the address, the product name and the quantity before saving.
- Lets the customer cancel or edit an order by its number.
- Saves orders to `orders.xlsx`.

## Team

Ahad Adel, Shadin Almubark, Tomader Alawad, Yousra Jamal. Monitor: Adam Logmam.

The store data (`data/bclear_data.json`) comes from the team repo: Shadin-Almubark/customer-service-chatbot---Genix-team.

## Run it

You need two secrets, and they go in environment variables only, never in the code:

- `TELEGRAM_TOKEN`: from @BotFather
- `GROQ_API_KEY`: from console.groq.com

### On your computer or in Colab (easiest)

```
pip install -r requirements.txt
cp .env.example .env      # then fill in the two values
python app.py
```

In Colab, set the values first, then run the file:

```python
import os
os.environ["TELEGRAM_TOKEN"] = "..."
os.environ["GROQ_API_KEY"] = "..."
!python app.py
```

The bot answers only while this process is running.

### On Render (free web service)

1. Push this folder to GitHub (`.env` and `orders.xlsx` are already git-ignored).
2. On Render, create a Web Service from the repo.
3. Build command: `pip install -r requirements.txt`. Start command: `python app.py`.
4. Add the environment variables `TELEGRAM_TOKEN`, `GROQ_API_KEY` and `WEBHOOK_SECRET` (any long random text).
5. Render gives the service its public address by itself. The bot registers its webhook on start.

Limits of the free tier: the service sleeps after about 15 minutes without messages, so the first reply after a break is slow. The disk is temporary, so `orders.xlsx` is erased on every restart or deploy. For real use, orders need a database or a Google Sheet.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model name |
| `RETRIEVAL` | `full` | `full` sends the whole store file to the model. `e5` uses semantic search and needs `requirements-semantic.txt` and about 2 GB of RAM |
| `DATA_PATH` | `data/bclear_data.json` | Store data |
| `ORDERS_PATH` | `orders.xlsx` | Where orders are saved |
| `WEBHOOK_SECRET` | none | Protects the webhook endpoint |

If the bot sometimes sends nothing, the model may be spending its token budget on reasoning. The code retries once with a larger budget. You can raise the limits in `chatbot.py` if it keeps happening.

## Tests

```
pip install -r requirements-dev.txt
pytest
```

The tests use a fake model, so they need no keys and no internet.

## Changes from the original notebook

- The Telegram token is no longer written in the code.
- The old Groq model (`qwen/qwen3-32b`) was shut down in July 2026, so the bot moved to `openai/gpt-oss-120b`.
- Questions now get the store data as context. Before, the Telegram handler sent the question without it.
- The terminal input loop was removed. One function handles every message, for each customer separately.
- Phone and address are validated in every message, not only when all fields arrive together.
- Order numbers are assigned when the order is saved, so there are no gaps and no duplicates.
- Error details stay in the server log. The customer sees a short friendly message.

## Ideas to improve

The data file has 45 FAQ entries and a policies section that the current prompt does not use. Adding them to the context would give better answers.
