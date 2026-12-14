import json
import os
import sys

import pytest

os.environ.setdefault("TELEGRAM_TOKEN", "123456:TEST-TOKEN-NOT-REAL")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chatbot  # noqa: E402

PRODUCT = "واقي شمس جلامور سائل SPF50"
OTHER_PRODUCT = "غسول Brightening المشرق"


class FakeModel:
    """Stands in for the Groq call. Each test says what the model 'returns' for each customer message."""

    def __init__(self):
        self.script = {}  # message text -> {"cats": [...], "extract": {...}, "edit": {...}}
        self.answer_contexts = []
        self.calls = 0

    def __call__(self, user_prompt, history=None, max_tokens=800):
        self.calls += 1
        if "Categories:" in user_prompt:
            text = user_prompt.rsplit("Message:\n", 1)[-1].strip()
            return json.dumps(self.script[text]["cats"])
        if "Extract the following information" in user_prompt:
            text = user_prompt.rsplit("Message:\n", 1)[-1].strip()
            return "```json\n" + json.dumps(self.script[text]["extract"], ensure_ascii=False) + "\n```"
        if "Extract edits" in user_prompt:
            text = user_prompt.rsplit("Message:\n", 1)[-1].strip()
            return json.dumps(self.script[text]["edit"], ensure_ascii=False)
        if "Answer the question using ONLY" in user_prompt:
            context, question = user_prompt.split("Context:\n", 1)[1].split("\nQuestion:\n", 1)
            self.answer_contexts.append(context)
            return f"ANSWER[{question.strip()}]"
        raise AssertionError("unexpected prompt: " + user_prompt[:80])


@pytest.fixture(autouse=True)
def clean_state(tmp_path, monkeypatch):
    monkeypatch.setattr(chatbot, "ORDERS_PATH", str(tmp_path / "orders.xlsx"))
    chatbot._sessions.clear()
    yield
    chatbot._sessions.clear()


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(chatbot, "ask_model", fake)
    return fake
