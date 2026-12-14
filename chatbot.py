"""Bclear Cosmetics customer-service bot: the logic shared by every front end.

A front end (Telegram, terminal, tests) only needs one function:

    reply = handle_message(user_id, text)

Everything else (retrieval, the language model, orders) lives in this file.
Secrets come from environment variables, never from the code.
"""
import difflib
import json
import logging
import os
import re
import threading
import unicodedata
from datetime import datetime

import numpy as np
import pandas as pd

from messages import MESSAGES

log = logging.getLogger("bclear.bot")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.environ.get("DATA_PATH", os.path.join(HERE, "data", "bclear_data.json"))
ORDERS_PATH = os.environ.get("ORDERS_PATH", "orders.xlsx")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
# "full": no embedding model. The store file is only about 3,000 characters, so the model gets all of it
#         as context. Light enough for a 512 MB free host.
# "e5":   semantic search with multilingual-e5-base + FAISS, as in the notebook (needs about 2 GB of RAM).
RETRIEVAL = os.environ.get("RETRIEVAL", "full").lower()
PRODUCT_MATCH_MIN = 0.60

with open(DATA_PATH, encoding="utf-8") as _f:
    STORE = json.load(_f)
SYSTEM_PROMPT = STORE["system_prompt"]
DOCUMENTS = [chunk["content"] for chunk in STORE["rag_chunks"]]
PRODUCTS = [p["name"] for p in STORE["products"] if p["available"] == "نعم"]


# ----------------------------------------------------------------------------
# Text helpers
# ----------------------------------------------------------------------------
_DIACRITICS = re.compile(r"[ً-ٰٟـ]")
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")


def normalize_ar(text):
    """Lower-case, drop diacritics, and unify the Arabic letter variants."""
    t = unicodedata.normalize("NFKC", str(text)).lower()
    t = _DIACRITICS.sub("", t)
    t = re.sub(r"[أإآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return t


def tokenize(text):
    """Words of the text, with the Arabic definite article and common prefixes removed."""
    tokens = []
    for word in re.findall(r"\w+", normalize_ar(text)):
        for prefix in _PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 3:
                word = word[len(prefix):]
                break
        tokens.append(word)
    return tokens


def detect_language(text):
    arabic = sum(1 for c in text if "؀" <= c <= "ۿ")
    english = sum(1 for c in text if "a" <= c.lower() <= "z")
    return "en" if english > arabic else "ar"


def msg(key, language="ar", **kwargs):
    template = MESSAGES[key].get(language, MESSAGES[key]["ar"])
    return template.format(**kwargs)


# ----------------------------------------------------------------------------
# Retrieval (RAG): two interchangeable backends
# ----------------------------------------------------------------------------
class FullContextRetriever:
    """Gives the model every chunk of the store file, and matches product names by fuzzy text match."""

    def __init__(self, documents, products):
        self.documents = documents
        self.products = products

    def search(self, query, top_k=3):
        return list(self.documents)

    def match_product(self, text):
        """Return (best product, score between 0 and 1)."""
        if not text:
            return None, 0.0
        q_tokens = set(tokenize(text))
        q_norm = " ".join(sorted(q_tokens))
        best, best_score = None, 0.0
        for product in self.products:
            p_tokens = set(tokenize(product))
            overlap = len(q_tokens & p_tokens) / len(q_tokens) if q_tokens else 0.0
            ratio = difflib.SequenceMatcher(None, q_norm, " ".join(sorted(p_tokens))).ratio()
            score = max(overlap, ratio)
            if score > best_score:
                best, best_score = product, score
        return best, float(best_score)


class SemanticRetriever:
    """multilingual-e5-base embeddings + FAISS, the same method as the notebook."""

    def __init__(self, documents, products, embedder=None):
        import faiss

        if embedder is None:
            from sentence_transformers import SentenceTransformer

            embedder = SentenceTransformer("intfloat/multilingual-e5-base")
        self.faiss = faiss
        self.embedder = embedder
        self.documents = documents
        self.products = products

        doc_vectors = self._encode(["passage: " + d for d in documents])
        self.doc_index = faiss.IndexFlatL2(doc_vectors.shape[1])
        self.doc_index.add(doc_vectors)

        product_vectors = self._encode(["passage: " + p for p in products])
        faiss.normalize_L2(product_vectors)
        self.product_index = faiss.IndexFlatIP(product_vectors.shape[1])
        self.product_index.add(product_vectors)

    def _encode(self, texts):
        return np.asarray(self.embedder.encode(texts, convert_to_numpy=True), dtype="float32")

    def search(self, query, top_k=3):
        _, ids = self.doc_index.search(self._encode(["query: " + query]), min(top_k, len(self.documents)))
        return [self.documents[i] for i in ids[0] if i >= 0]

    def match_product(self, text):
        if not text:
            return None, 0.0
        vector = self._encode(["query: " + str(text)])
        self.faiss.normalize_L2(vector)
        scores, ids = self.product_index.search(vector, 1)
        return self.products[ids[0][0]], float(scores[0][0])


def build_retriever():
    if RETRIEVAL == "e5":
        return SemanticRetriever(DOCUMENTS, PRODUCTS)
    return FullContextRetriever(DOCUMENTS, PRODUCTS)


RETRIEVER = build_retriever()


def retrieve_context(query, top_k=3):
    return "\n".join(RETRIEVER.search(query, top_k))


def resolve_product(name):
    """Map what the model extracted to a real product name. Returns (product, score)."""
    wanted = normalize_ar(name or "").strip()
    for product in PRODUCTS:
        if normalize_ar(product).strip() == wanted:
            return product, 1.0
    return RETRIEVER.match_product(name)


# ----------------------------------------------------------------------------
# Language model (Groq)
# ----------------------------------------------------------------------------
_client = None


def _groq():
    global _client
    if _client is None:
        from groq import Groq

        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set")
        _client = Groq(api_key=key)
    return _client


def ask_model(user_prompt, history=None, max_tokens=800):
    """One call to the model. Retries once with a bigger budget if the reply comes back empty."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + list(history or []) + [
        {"role": "user", "content": user_prompt}
    ]
    extra = {}
    if GROQ_MODEL.startswith("openai/gpt-oss"):
        # gpt-oss thinks before it answers, and the thinking counts against the token limit.
        extra = {"reasoning_effort": "low", "include_reasoning": False}
    for attempt in range(2):
        response = _groq().chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0,
            max_completion_tokens=max_tokens * (attempt + 1),
            **extra,
        )
        choice = response.choices[0]
        text = re.sub(r"<think>.*?</think>", "", choice.message.content or "", flags=re.S).strip()
        if text:
            return text
        log.warning("empty model reply (finish_reason=%s), attempt %d", choice.finish_reason, attempt + 1)
    return ""


def parse_json(text, want):
    """Parse JSON from a model reply. `want` is list or dict. Returns None if it cannot."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = text.replace("```json", "").replace("```", "").strip()
    try:
        value = json.loads(text)
    except ValueError:
        found = re.search(r"\[.*\]" if want is list else r"\{.*\}", text, flags=re.S)
        if not found:
            return None
        try:
            value = json.loads(found.group(0))
        except ValueError:
            return None
    return value if isinstance(value, want) else None


# ----------------------------------------------------------------------------
# Understanding the message
# ----------------------------------------------------------------------------
CATEGORIES = ["new_order", "inquiry", "cancel_order", "edit_order", "irrelevant"]


def classify_message(text, history=None):
    history_text = ""
    for turn in (history or [])[-4:]:
        role = "Customer" if turn["role"] == "user" else "Bot"
        history_text += f"{role}: {turn['content']}\n"
    prompt = f"""
This message may contain MORE than one intent.
-Conversation History:
{history_text}
Categories:
- new_order
- inquiry
- cancel_order
- edit_order
- irrelevant
IMPORTANT:
-Return JSON list of ALL categories that apply.
-Example: ["new_order", "inquiry"]
- User may speak Arabic or English
- Reply ONLY with JSON list

Message:
{text}
"""
    found = parse_json(ask_model(prompt, max_tokens=500), list)
    if found is None:
        return ["irrelevant"]
    return [c for c in found if c in CATEGORIES] or ["irrelevant"]


_INTERRUPT_PHRASES = ["غيرت رايي", "إلغاء", "الغاء", "cancel", "وقف الطلب", "ما داير", "ما دايرة", "تعديل الطلب", "عدل الطلب"]
_QUESTION_WORDS = {"شنو", "كم", "هل", "كيف", "what", "how", "price", "السعر"}


def is_interrupt_message(text):
    t = text.lower()
    return any(phrase in t for phrase in _INTERRUPT_PHRASES)


def is_question_message(text):
    t = text.lower()
    if "?" in t or "؟" in t:
        return True
    return bool(_QUESTION_WORDS & set(re.findall(r"\w+", t)))


# ----------------------------------------------------------------------------
# Answering questions
# ----------------------------------------------------------------------------
def answer_inquiry(text, language="ar"):
    context = retrieve_context(text)
    prompt = f"""
Answer the question using ONLY the context below.
IMPORTANT:
- Reply in {language}
- Do not invent information
- If answer is not found reply EXACTLY:
"عذراً، هذه المعلومة غير متوفرة."

Context:
{context}
Question:
{text}
"""
    return ask_model(prompt, max_tokens=1500) or msg("default", language)


# ----------------------------------------------------------------------------
# Orders
# ----------------------------------------------------------------------------
_orders_lock = threading.Lock()

REQUIRED_FIELDS = {
    "ar": {"customer_name": "الاسم", "phone_number": "رقم الجوال", "address": "العنوان", "items": "المنتجات"},
    "en": {"customer_name": "Name", "phone_number": "Phone Number", "address": "Address", "items": "Products"},
}


def get_missing_fields(order, language="ar"):
    labels = REQUIRED_FIELDS.get(language, REQUIRED_FIELDS["ar"])
    return [label for field, label in labels.items() if not order.get(field)]


def validate_phone(phone):
    phone = str(phone).replace("+", "").strip()
    return phone.isdigit() and 7 <= len(phone) <= 15


def validate_quantity(quantity):
    if isinstance(quantity, float) and quantity.is_integer():
        quantity = int(quantity)
    return str(quantity).isdigit() and int(quantity) > 0


def extract_order(text, language="ar"):
    """Ask the model for the order details in one message. Returns (data, error_message)."""
    prompt = f"""
Extract the following information from the message.
IMPORTANT:
- User may speak Arabic or English.
- Return JSON only.
- Never invent missing values; return null for missing.
- Available products: {', '.join(PRODUCTS)}
- Convert quantity words to numbers (واحد=1, اثنين=2, three=3, etc.)
- Always return quantity as a number.

Fields:
- customer_name
- phone_number
- address
- items (list of products with product and quantity)
- notes

items must be a JSON list:
"items": [ {{"product": "...", "quantity": ...}}, ... ]

Example output:
{{
    "customer_name": "أحمد",
    "phone_number": "0912345678",
    "address": "الخرطوم",
    "items": [ {{"product": "واقي شمس جلامور سائل SPF50", "quantity": 2}} ],
    "notes": null
}}

If the message only contains personal details (name, phone, address) and no items, return items as an empty list [].

Message:
{text}
"""
    raw = parse_json(ask_model(prompt, max_tokens=800), dict)
    if raw is None:
        return None, msg("load_error", language)

    data = {"items": []}
    if raw.get("customer_name"):
        data["customer_name"] = str(raw["customer_name"]).strip()
    if raw.get("notes"):
        data["notes"] = str(raw["notes"]).strip()
    if raw.get("phone_number"):
        phone = str(raw["phone_number"]).strip()
        if not validate_phone(phone):
            return None, msg("phone_invalid", language)
        data["phone_number"] = phone
    if raw.get("address"):
        address = str(raw["address"]).strip()
        if len(address) < 5:
            return None, msg("address_invalid", language)
        data["address"] = address

    raw_items = raw.get("items") if isinstance(raw.get("items"), list) else []
    for item in raw_items:
        name = (item or {}).get("product") if isinstance(item, dict) else None
        if not name:
            continue
        product, score = resolve_product(name)
        if score < PRODUCT_MATCH_MIN:
            return None, msg("invalid_product", language, product=name)
        quantity = item.get("quantity")
        if not validate_quantity(quantity):
            return None, msg("invalid_quantity", language, product=product)
        data["items"].append({"product": product, "quantity": int(quantity)})
    return data, None


def merge_order_data(old, new):
    for key in ("customer_name", "phone_number", "address", "notes"):
        if new.get(key):
            old[key] = new[key]
    old.setdefault("items", [])
    for new_item in new.get("items") or []:
        for old_item in old["items"]:
            if old_item["product"] == new_item["product"]:
                old_item["quantity"] = new_item["quantity"]
                break
        else:
            old["items"].append(dict(new_item))
    return old


def _read_orders():
    if os.path.exists(ORDERS_PATH):
        return pd.read_excel(ORDERS_PATH)
    return None


def save_order(order):
    """Write a finished order to the Excel file. The order number is given here, under a lock."""
    with _orders_lock:
        df = _read_orders()
        number = int(df["رقم الطلب"].max()) + 1 if df is not None and len(df) else 1
        order["order_number"] = number
        row = {
            "رقم الطلب": number,
            "التاريخ والوقت": order["datetime"],
            "اسم العميل": order["customer_name"],
            "رقم الجوال": order["phone_number"],
        }
        for i, item in enumerate(order["items"], start=1):
            row[f"منتج {i}"] = item["product"]
            row[f"كمية {i}"] = item["quantity"]
        row["العنوان"] = order["address"]
        row["ملاحظات"] = order.get("notes") or "لا يوجد"
        row["الحالة"] = order["status"]
        new_row = pd.DataFrame([row])
        df = new_row if df is None else pd.concat([df, new_row], ignore_index=True)
        df.to_excel(ORDERS_PATH, index=False)
    return number


def cancel_order(text, language="ar"):
    found = re.search(r"\d+", text)
    if not found:
        return msg("cancel_need_number", language)
    number = int(found.group())
    with _orders_lock:
        df = _read_orders()
        if df is None or not (df["رقم الطلب"] == number).any():
            return msg("cancel_not_found", language)
        df.loc[df["رقم الطلب"] == number, "الحالة"] = "إلغاء الطلب"
        df.to_excel(ORDERS_PATH, index=False)
    return msg("cancel_success", language, order_number=number)


def edit_order(text, language="ar"):
    found = re.search(r"\d+", text)
    if not found:
        return msg("edit_need_number", language)
    number = int(found.group())
    df = _read_orders()
    if df is None or not (df["رقم الطلب"] == number).any():
        return msg("edit_not_found", language)

    prompt = f"""
Extract edits from the message.
IMPORTANT:
- User may speak Arabic or English
- Return JSON only
- Only extract mentioned fields
- If field not mentioned do NOT include it
- Convert quantity words to numbers:
  واحد/وحدة = 1
  اثنين = 2
  ثلاثة = 3
  one = 1
  two = 2
- Always return quantity as a number
Fields:
- items (list of products to change)
- address
- phone_number
- notes
Example output:
{{
    "items": [{{"product": "كيبورد", "quantity": 1}}],
    "address": "أم درمان"
}}
Message:
{text}
"""
    edits = parse_json(ask_model(prompt, max_tokens=600), dict)
    if edits is None:
        return msg("edit_parse_error", language)

    # Check everything first, so a bad edit changes nothing.
    changes = {}
    for field, column in (("address", "العنوان"), ("phone_number", "رقم الجوال"), ("notes", "ملاحظات")):
        if edits.get(field):
            if field == "phone_number" and not validate_phone(edits[field]):
                return msg("phone_invalid", language)
            changes[column] = edits[field]
    item_edits = []
    for item in edits.get("items") or []:
        if not isinstance(item, dict) or not item.get("product"):
            continue
        product, score = resolve_product(item["product"])
        if score < PRODUCT_MATCH_MIN:
            return msg("edit_invalid_product", language)
        if not validate_quantity(item.get("quantity")):
            return msg("edit_invalid_quantity", language)
        item_edits.append((product, int(item["quantity"])))

    with _orders_lock:
        df = _read_orders()
        mask = df["رقم الطلب"] == number
        if not mask.any():
            return msg("edit_not_found", language)
        for column, value in changes.items():
            df.loc[mask, column] = value
        for product, quantity in item_edits:
            slot, i = None, 1
            while f"منتج {i}" in df.columns:
                current = df.loc[mask, f"منتج {i}"].iloc[0]
                if current == product:
                    slot = i
                    break
                if slot is None and pd.isna(current):
                    slot = i
                i += 1
            slot = slot or i
            df.loc[mask, f"منتج {slot}"] = product
            df.loc[mask, f"كمية {slot}"] = quantity
        df.loc[mask, "الحالة"] = "معدّلة"
        df.to_excel(ORDERS_PATH, index=False)
    return msg("edit_success", language, order_number=number)


# ----------------------------------------------------------------------------
# The conversation
# ----------------------------------------------------------------------------
_sessions = {}
_sessions_lock = threading.Lock()


def _session(user_id):
    with _sessions_lock:
        return _sessions.setdefault(str(user_id), {"history": [], "order": None})


def reset_session(user_id):
    with _sessions_lock:
        _sessions.pop(str(user_id), None)


def _missing_text(order, language):
    return msg("missing_fields", language, fields="\n- ".join(get_missing_fields(order, language)))


def _finish_order(session, language):
    order = session["order"]
    order["datetime"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    order["status"] = "مؤكدة"
    number = save_order(order)
    items_text = "\n".join(f"- {item['product']} × {item['quantity']}" for item in order["items"])
    session["order"] = None
    return msg("order_confirmed", language, order_number=number, items=items_text)


def _handle_pending_order(session, text, language):
    order = session["order"]
    if is_interrupt_message(text):
        categories = classify_message(text, session["history"][:-1])
        has_number = bool(re.search(r"\d+", text))
        if "cancel_order" in categories and has_number:
            return cancel_order(text, language)  # a saved order
        if "edit_order" in categories and has_number:
            return edit_order(text, language)  # a saved order
        if "edit_order" not in categories:
            session["order"] = None
            return msg("pending_cancelled", language)
        # "edit_order" without a number: the customer is changing the order being built, so go on below.

    if is_question_message(text):
        reply = answer_inquiry(text, language)
        if get_missing_fields(order, language):
            reply += "\n\n" + _missing_text(order, language)
        return reply

    data, error = extract_order(text, language)
    if data is None:
        return error
    merge_order_data(order, data)
    if get_missing_fields(order, language):
        return _missing_text(order, language)
    return _finish_order(session, language)


def _start_order(session, text, language):
    data, error = extract_order(text, language)
    if data is None:
        return error
    session["order"] = merge_order_data({}, data)
    if get_missing_fields(session["order"], language):
        return _missing_text(session["order"], language)
    return _finish_order(session, language)


def _handle_new_message(session, text, language):
    categories = classify_message(text, session["history"][:-1])
    parts = []
    if "new_order" in categories:
        parts.append(_start_order(session, text, language))
    if "inquiry" in categories:
        parts.append(answer_inquiry(text, language))
        if session["order"] and get_missing_fields(session["order"], language):
            parts.append(_missing_text(session["order"], language))
    if "cancel_order" in categories:
        parts.append(cancel_order(text, language))
    if "edit_order" in categories:
        parts.append(edit_order(text, language))
    return "\n\n".join(parts) or msg("default", language)


def handle_message(user_id, text):
    """Take one customer message and return the reply."""
    text = (text or "").strip()
    session = _session(user_id)
    language = detect_language(text)
    session["history"].append({"role": "user", "content": text})
    if session["order"]:
        reply = _handle_pending_order(session, text, language)
    else:
        reply = _handle_new_message(session, text, language)
    session["history"] = (session["history"] + [{"role": "assistant", "content": reply}])[-20:]
    return reply


if __name__ == "__main__":  # a quick terminal chat: python chatbot.py
    logging.basicConfig(level=logging.INFO)
    print("Type a message (Ctrl+C to stop)")
    while True:
        print("Bot:", handle_message("terminal", input("You: ")), "\n")
