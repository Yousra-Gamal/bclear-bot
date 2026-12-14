import threading
from types import SimpleNamespace

import pandas as pd
import pytest

import chatbot
from conftest import OTHER_PRODUCT, PRODUCT

FULL_ORDER = {
    "customer_name": "سارة",
    "phone_number": "0912345678",
    "address": "الخرطوم بحري شارع النيل",
    "items": [{"product": PRODUCT, "quantity": 2}],
    "notes": None,
}


def orders():
    return pd.read_excel(chatbot.ORDERS_PATH)


def test_order_in_one_message_is_saved(model):
    model.script["عايزة 2 واقي شمس سائل، اسمي سارة"] = {"cats": ["new_order"], "extract": FULL_ORDER}
    reply = chatbot.handle_message(1, "عايزة 2 واقي شمس سائل، اسمي سارة")
    assert "تم تأكيد طلبك" in reply and "رقم الطلب: 1" in reply and PRODUCT in reply
    row = orders().iloc[0]
    assert row["اسم العميل"] == "سارة" and row["كمية 1"] == 2 and row["الحالة"] == "مؤكدة"
    assert row["ملاحظات"] == "لا يوجد"


def test_order_in_pieces_and_bad_phone_is_rejected(model):
    model.script["عايزة واقي شمس سائل"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": PRODUCT, "quantity": 1}]},
    }
    reply = chatbot.handle_message(1, "عايزة واقي شمس سائل")
    assert "الاسم" in reply and "رقم الجوال" in reply and "العنوان" in reply and "المنتجات" not in reply

    model.script["رقمي abc"] = {"extract": {"phone_number": "abc"}}
    assert chatbot.handle_message(1, "رقمي abc") == chatbot.msg("phone_invalid")
    assert not pd.io.common.file_exists(chatbot.ORDERS_PATH)  # nothing saved
    assert chatbot._session(1)["order"] is not None  # still waiting for the right details

    model.script["سارة 0912345678"] = {"extract": {"customer_name": "سارة", "phone_number": "0912345678"}}
    assert "العنوان" in chatbot.handle_message(1, "سارة 0912345678")

    model.script["الخرطوم بحري شارع النيل"] = {"extract": {"address": "الخرطوم بحري شارع النيل"}}
    reply = chatbot.handle_message(1, "الخرطوم بحري شارع النيل")
    assert "تم تأكيد طلبك" in reply
    assert chatbot._session(1)["order"] is None
    assert orders().iloc[0]["رقم الجوال"] == 912345678 or str(orders().iloc[0]["رقم الجوال"]).endswith("912345678")


def test_changing_the_quantity_while_the_order_is_open(model):
    model.script["عايزة واقي شمس سائل"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": PRODUCT, "quantity": 1}]},
    }
    chatbot.handle_message(1, "عايزة واقي شمس سائل")
    model.script["خليها 3"] = {"extract": {"items": [{"product": PRODUCT, "quantity": 3}]}}
    chatbot.handle_message(1, "خليها 3")
    assert chatbot._session(1)["order"]["items"] == [{"product": PRODUCT, "quantity": 3}]


def test_question_while_order_is_open_gets_answer_and_reminder(model):
    model.script["عايزة واقي شمس سائل"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": PRODUCT, "quantity": 1}]},
    }
    chatbot.handle_message(1, "عايزة واقي شمس سائل")
    reply = chatbot.handle_message(1, "كم سعر الغسول؟")
    assert reply.startswith("ANSWER[كم سعر الغسول؟]") and "الاسم" in reply


def test_cancel_the_open_order(model):
    model.script["عايزة واقي شمس سائل"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": PRODUCT, "quantity": 1}]},
    }
    chatbot.handle_message(1, "عايزة واقي شمس سائل")
    model.script["غيرت رايي"] = {"cats": ["cancel_order"]}
    assert chatbot.handle_message(1, "غيرت رايي") == chatbot.msg("pending_cancelled")
    assert chatbot._session(1)["order"] is None


def test_unknown_product_is_refused_and_nothing_is_kept(model):
    model.script["عايز كيبورد"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": "كيبورد", "quantity": 1}]},
    }
    assert chatbot.handle_message(1, "عايز كيبورد") == chatbot.msg("invalid_product", product="كيبورد")
    assert chatbot._session(1)["order"] is None


def test_zero_quantity_is_refused(model):
    model.script["صفر"] = {"cats": ["new_order"], "extract": {"items": [{"product": PRODUCT, "quantity": 0}]}}
    assert chatbot.handle_message(1, "صفر") == chatbot.msg("invalid_quantity", product=PRODUCT)


def test_cancel_and_edit_a_saved_order(model):
    model.script["order a"] = {"cats": ["new_order"], "extract": FULL_ORDER}
    chatbot.handle_message(1, "order a")

    model.script["عدل الطلب رقم 1 خليها 3 والعنوان ام درمان"] = {
        "cats": ["edit_order"],
        "edit": {"items": [{"product": PRODUCT, "quantity": 3}], "address": "ام درمان الثورة"},
    }
    assert "تم تعديل الطلب رقم 1" in chatbot.handle_message(1, "عدل الطلب رقم 1 خليها 3 والعنوان ام درمان")
    row = orders().iloc[0]
    assert row["كمية 1"] == 3 and row["العنوان"] == "ام درمان الثورة" and row["الحالة"] == "معدّلة"

    model.script["اضيفي غسول للطلب رقم 1"] = {
        "cats": ["edit_order"],
        "edit": {"items": [{"product": OTHER_PRODUCT, "quantity": 1}]},
    }
    chatbot.handle_message(1, "اضيفي غسول للطلب رقم 1")
    row = orders().iloc[0]
    assert row["منتج 1"] == PRODUCT and row["كمية 1"] == 3  # the first product is untouched
    assert row["منتج 2"] == OTHER_PRODUCT and row["كمية 2"] == 1

    model.script["الغي الطلب رقم 1"] = {"cats": ["cancel_order"]}
    assert "تم إلغاء الطلب رقم 1" in chatbot.handle_message(1, "الغي الطلب رقم 1")
    assert orders().iloc[0]["الحالة"] == "إلغاء الطلب"

    model.script["الغي الطلب رقم 9"] = {"cats": ["cancel_order"]}
    assert chatbot.handle_message(1, "الغي الطلب رقم 9") == chatbot.msg("cancel_not_found")


def test_a_bad_edit_changes_nothing(model):
    model.script["order a"] = {"cats": ["new_order"], "extract": FULL_ORDER}
    chatbot.handle_message(1, "order a")
    model.script["عدل الطلب رقم 1"] = {
        "cats": ["edit_order"],
        "edit": {"address": "عنوان جديد طويل", "phone_number": "xx"},
    }
    assert chatbot.handle_message(1, "عدل الطلب رقم 1") == chatbot.msg("phone_invalid")
    assert orders().iloc[0]["العنوان"] == FULL_ORDER["address"]


def test_inquiry_gets_the_store_context(model):
    model.script["كم سعر الغسول؟"] = {"cats": ["inquiry"]}
    reply = chatbot.handle_message(1, "كم سعر الغسول؟")
    assert reply == "ANSWER[كم سعر الغسول؟]"
    assert "غسول" in model.answer_contexts[0]


def test_irrelevant_message_gets_the_default_reply(model):
    model.script["hello"] = {"cats": ["irrelevant"]}
    assert chatbot.handle_message(1, "hello") == chatbot.msg("default", "en")


def test_two_customers_do_not_share_an_order(model):
    model.script["عايزة واقي شمس سائل"] = {
        "cats": ["new_order"],
        "extract": {"items": [{"product": PRODUCT, "quantity": 1}]},
    }
    chatbot.handle_message(1, "عايزة واقي شمس سائل")
    assert chatbot._session(1)["order"] and chatbot._session(2)["order"] is None
    chatbot.reset_session(1)
    assert chatbot._session(1)["order"] is None


def test_order_numbers_are_unique_when_orders_arrive_together():
    def one(i):
        chatbot.save_order({"datetime": "now", "customer_name": f"c{i}", "phone_number": "0912345678",
                            "items": [{"product": PRODUCT, "quantity": 1}], "address": "address here",
                            "status": "مؤكدة"})

    threads = [threading.Thread(target=one, args=(i,)) for i in range(15)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(orders()["رقم الطلب"]) == list(range(1, 16))


def test_model_json_is_parsed_even_when_wrapped_in_text():
    assert chatbot.parse_json('Sure! ["inquiry"] hope that helps', list) == ["inquiry"]
    assert chatbot.parse_json('```json\n{"a": 1}\n```', dict) == {"a": 1}
    assert chatbot.parse_json("<think>x</think>[1]", list) == [1]
    assert chatbot.parse_json("not json", dict) is None
    assert chatbot.parse_json('{"a": 1}', list) is None


def test_message_helpers():
    assert not chatbot.is_question_message("الكمية 2")  # "كم" inside "الكمية" is not a question
    assert chatbot.is_question_message("كم السعر") and chatbot.is_question_message("هل متوفر؟")
    assert chatbot.is_interrupt_message("غيرت رايي") and not chatbot.is_interrupt_message("تمام")
    assert chatbot.detect_language("hello there") == "en" and chatbot.detect_language("مرحبا") == "ar"
    assert chatbot.validate_quantity("2") and chatbot.validate_quantity(2.0)
    assert not chatbot.validate_quantity(0) and not chatbot.validate_quantity(None)
    assert chatbot.validate_phone("+249912345678") and not chatbot.validate_phone("12")


def test_every_available_product_name_is_found_exactly():
    for name in chatbot.PRODUCTS:
        assert chatbot.resolve_product(name) == (name, 1.0)
    assert chatbot.resolve_product("كيبورد")[1] < chatbot.PRODUCT_MATCH_MIN


class FakeGroq:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.replies.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")])


def test_empty_model_reply_is_retried_with_a_bigger_budget(monkeypatch):
    fake = FakeGroq(["", "  <think>x</think>done "])
    monkeypatch.setattr(chatbot, "_groq", lambda: fake)
    monkeypatch.setattr(chatbot, "GROQ_MODEL", "openai/gpt-oss-120b")
    assert chatbot.ask_model("hi", max_tokens=100) == "done"
    first, second = fake.calls
    assert first["max_completion_tokens"] == 100 and second["max_completion_tokens"] == 200
    assert first["model"] == "openai/gpt-oss-120b"
    assert first["reasoning_effort"] == "low" and first["include_reasoning"] is False
    assert first["messages"][0]["role"] == "system" and first["messages"][-1]["content"] == "hi"


def test_reasoning_options_are_only_sent_to_gpt_oss(monkeypatch):
    fake = FakeGroq(["ok"])
    monkeypatch.setattr(chatbot, "_groq", lambda: fake)
    monkeypatch.setattr(chatbot, "GROQ_MODEL", "some/other-model")
    chatbot.ask_model("hi")
    assert "reasoning_effort" not in fake.calls[0] and "include_reasoning" not in fake.calls[0]


def test_semantic_retriever_with_a_stand_in_embedder():
    pytest.importorskip("faiss")
    import numpy as np

    class FakeEmbedder:  # hashes letters into a vector, so texts that share words end up close together
        def encode(self, texts, convert_to_numpy=True):
            out = np.zeros((len(texts), 64), dtype="float32")
            for row, text in enumerate(texts):
                for word in text.split():
                    out[row, hash(word) % 64] += 1
            return out

    docs = ["sunscreen spf protection", "face wash cleanser", "gift box set"]
    products = ["Gift Box", "Face Wash"]
    retriever = chatbot.SemanticRetriever(docs, products, embedder=FakeEmbedder())
    assert retriever.search("which cleanser face wash", top_k=1) == ["face wash cleanser"]
    assert retriever.match_product("Gift Box")[0] == "Gift Box"
    assert retriever.match_product("")[0] is None
