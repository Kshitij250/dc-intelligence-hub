"""
test_groq_fallback.py

Can be placed EITHER:
  - inside Services/  (next to company_rag_service.py), or
  - at your project root (next to the Services/ folder)

Run it with:
    python Services/test_groq_fallback.py     (if placed inside Services/)
    python test_groq_fallback.py               (if placed at project root)

Verifies the Groq model fallback chain and extractive fallback logic in
company_rag_service.py WITHOUT calling the real Groq API, touching your
database, or crawling anything. Pure logic test — takes a couple seconds.

If this fails, something is wrong with the fallback code itself, before
you even get to testing it against a live company/site.
"""
import os
import sys
import types

# ── Auto-detect project root regardless of where this file lives ───────
# If this script sits inside Services/, its own folder name will be
# "Services" -- in that case the actual project root (the thing that
# needs to be on sys.path so `from Services import ...` resolves) is one
# level up. If it's sitting at the project root already (next to the
# Services/ folder), use its own folder directly.
_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE) if os.path.basename(_HERE) == "Services" else _HERE
sys.path.insert(0, _PROJECT_ROOT)

from Services import company_rag_service as m


class FakeChoice:
    def __init__(self, content):
        self.message = types.SimpleNamespace(content=content)


class FakeCompletion:
    def __init__(self, content):
        self.choices = [FakeChoice(content)]


class Fake429(Exception):
    def __init__(self):
        super().__init__("Rate limit reached for model on tokens per day (TPD)")
        self.status_code = 429


def test_fallback_to_second_model():
    call_log = []

    def fake_create(model, messages, temperature, max_tokens):
        call_log.append(model)
        if model == "llama-3.3-70b-versatile":
            raise Fake429()
        return FakeCompletion(f"answer from {model}")

    class FakeClient:
        class chat:
            class completions:
                create = staticmethod(fake_create)

    m._get_groq_client = lambda: FakeClient()
    result = m._groq_chat([{"role": "user", "content": "hi"}])

    assert result == "answer from llama-3.1-8b-instant", result
    assert call_log == ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"], call_log
    print("✅ TEST 1 PASSED: primary model 429 -> correctly fell back to next model")
    print(f"   call order: {call_log}")


def test_all_models_exhausted_raises_cleanly():
    call_log = []

    def fake_create_all_429(model, messages, temperature, max_tokens):
        call_log.append(model)
        raise Fake429()

    class FakeClient:
        class chat:
            class completions:
                create = staticmethod(fake_create_all_429)

    m._get_groq_client = lambda: FakeClient()

    try:
        m._groq_chat([{"role": "user", "content": "hi"}])
        raise AssertionError("expected RuntimeError, none was raised")
    except RuntimeError as e:
        assert call_log == m.GROQ_MODEL_FALLBACK_CHAIN, call_log
        print("✅ TEST 2 PASSED: all 3 models exhausted -> clean RuntimeError raised")
        print(f"   tried all models: {call_log}")
        print(f"   message shown: {e}")


def test_ask_company_degrades_gracefully():
    # ask_company should NEVER raise/crash even if every Groq model is
    # rate-limited -- it should degrade to a labeled raw-excerpt answer.
    m.query_chunks = lambda company, q, top_k=4: [
        {"text": "CtrlS is a data center company based in Hyderabad, India, offering colocation services.",
         "url": "https://ctrls.com/about", "title": "About"}
    ]
    answer = m.ask_company("CtrlS", "What does the company do?")
    assert "AI summarization is temporarily unavailable" in answer, answer
    assert "CtrlS is a data center company" in answer, answer
    print("✅ TEST 3 PASSED: ask_company() degraded gracefully, did not crash")
    print(f"   returned: {answer[:120]}...")


if __name__ == "__main__":
    print(f"Fallback chain configured as: {m.GROQ_MODEL_FALLBACK_CHAIN}")
    print(f"Crawl time budget: {m.CRAWL_TOTAL_BUDGET_SECONDS}s\n")

    test_fallback_to_second_model()
    print()
    test_all_models_exhausted_raises_cleanly()
    print()
    test_ask_company_degrades_gracefully()

    print("\nAll fallback logic tests passed. This confirms the CODE is correct —")
    print("it does not yet confirm your live Groq key, MySQL DB, or crawler work,")
    print("which you should still test with a real small run (see steps below).")