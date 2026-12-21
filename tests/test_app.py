import json
from pathlib import Path

import httpx2
import openai
import pytest
from streamlit.testing.v1 import AppTest

import readers
from checks import CONFIG
from make_w2s import KINDS, USUAL_LAYOUT, make_one, numbers
from simulate import careful_reading
from w2_pdf import text_of, to_pdf

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")
HOSTED = CONFIG["hosted"]


def new_page(key=None):
    """The app with test secrets only, so a real key saved on this computer is never used."""
    page = AppTest.from_file(APP, default_timeout=60)
    page.secrets["tests"] = "no real keys"
    if key:
        page.secrets[HOSTED["api_key_env"]] = key
    return page


def open_sample(index, reading=None, key=None):
    page = new_page(key).run()
    page.selectbox[0].select_index(index).run()
    if reading:
        page.radio[0].set_value(next(o for o in page.radio[0].options if o.startswith(reading))).run()
    assert not page.exception
    return page


def summary(page):
    return next(m.value for m in page.markdown if m.value.startswith("A person checks"))


@pytest.fixture
def hosted(monkeypatch):
    """Stands in for the hosted model: notes each call and answers from a lookup of known W-2s."""
    calls, answers, limited = [], {}, set()

    def fake(text, cfg):
        calls.append({k: cfg.get(k) for k in ("name", "base_url", "api_key")})
        if cfg["name"] in limited:
            raise openai.RateLimitError("free limit", body=None, response=httpx2.Response(
                429, request=httpx2.Request("POST", cfg["base_url"])))
        return json.dumps(answers.get(text, {}))

    monkeypatch.setitem(readers.PROVIDERS, "openai_compatible", fake)
    return calls, answers, limited


def test_typical_client_needs_one_check():
    page = open_sample(0, "Qwen3.5 4B")
    assert "1 of 23 figures" in summary(page)


def test_teacher_gets_a_note_not_a_false_alarm():
    page = open_sample(2, "Qwen3.5 4B")
    assert "0 of 10 figures" in summary(page)
    assert any("not covered by Social Security" in i.value for i in page.info)


def test_planted_mistakes_and_held_w2s():
    page = open_sample(3, "Planted")
    assert any("Planted mistakes" in c.value for c in page.caption)
    assert any("for 2025" in e.value for e in page.error)
    assert "2 W-2(s) held" in summary(page)


def test_make_a_new_w2_catches_the_default_mistake():
    page = new_page().run()
    assert not page.exception
    assert page.radio(key="make_reader").value == "simulated"        # no key: no live AI offered
    assert any("The checks sent 2 of 2 to a person" in m.value for m in page.markdown)


def test_make_a_new_w2_explains_the_mistake_only_the_track_record_catches():
    page = new_page().run()
    page.selectbox(key="make_kind").select_index(1).run()              # restaurant server on TipTrack
    page.checkbox(key="make_mistake|next_box").check().run()
    assert not page.exception and not any("Missed" in e.value for e in page.error)
    page.checkbox(key="make_track").uncheck().run()
    assert any("Missed: Box 1 wages" in e.value and "track record" in e.value for e in page.error)


def test_make_a_new_w2_refuses_impossible_numbers():
    page = new_page().run()
    tips = next(n for n in page.number_input if n.key and n.key.endswith("|tips"))
    tips.set_value(1_900_000.0).run()
    assert not page.exception
    assert any("can't be more than" in e.value for e in page.error)


# ---------- the hosted model (a fake stands in; no test calls a real API) ----------

def test_with_a_key_the_hosted_model_reads_a_made_w2_and_is_graded(hosted):
    calls, answers, _ = hosted
    kind = next(iter(KINDS))
    made, truth = make_one(kind, USUAL_LAYOUT[kind], numbers(kind, 1), CONFIG["tax_year"], 1)
    pulled = text_of(to_pdf(made))                                   # the model reads the text from the PDF
    answers[pulled] = careful_reading(pulled, truth)
    page = new_page(key="test-key-123").run()
    assert page.radio(key="make_reader").value == "hosted"           # live AI is the default when offered
    page.button(key="make_read").click().run()
    assert not page.exception
    assert calls == [{"name": HOSTED["names"][0], "base_url": HOSTED["base_url"], "api_key": "test-key-123"}]
    assert any("This reading is right everywhere" in m.value for m in page.markdown)
    shown = [*page.markdown, *page.caption, *page.error, *page.warning, *page.info, *page.json, *page.text]
    assert not any("test-key-123" in str(e.value) for e in shown)


def test_hosted_reading_moves_to_the_next_free_model_at_its_limit(hosted):
    calls, _, limited = hosted
    limited.add(HOSTED["names"][0])
    page = new_page(key="k").run()
    page.button(key="make_read").click().run()
    assert not page.exception
    assert [c["name"] for c in calls] == HOSTED["names"][:2]
    assert any(HOSTED["names"][1] in e.label for e in page.expander)


def test_hosted_reading_says_so_when_every_free_model_is_at_its_limit(hosted):
    _, _, limited = hosted
    limited.update(HOSTED["names"])
    page = new_page(key="k").run()
    page.button(key="make_read").click().run()
    assert not page.exception
    assert any("at its limit" in e.value for e in page.error)


def test_sample_client_read_live_by_the_hosted_model(hosted):
    _, answers, _ = hosted
    recorded = ROOT / "runs" / "qwen3.5_4b" / "samples" / "1_typical" / "w2"
    for path in (ROOT / "samples" / "1_typical" / "w2").glob("*.txt"):
        answers[path.read_text()] = json.loads((recorded / path.with_suffix(".json").name).read_text())["parsed"]
    page = open_sample(0, "Live AI", key="k")
    assert "1 of 23 figures" in summary(page)
    assert any("Read live just now" in c.value for c in page.caption)


def test_the_made_w2_is_a_pdf_you_can_download():
    page = new_page().run()
    assert not page.exception
    assert page.get("download_button") and any(
        "Download this W-2 as a PDF" in str(b.proto.label) for b in page.get("download_button"))
    assert page.get("image")                                           # the PDF is shown as a picture
