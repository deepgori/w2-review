from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def open_sample(index, reading=None):
    page = AppTest.from_file(APP, default_timeout=60).run()
    page.selectbox[0].select_index(index).run()
    if reading:
        page.radio[0].set_value(next(o for o in page.radio[0].options if o.startswith(reading))).run()
    assert not page.exception
    return page


def summary(page):
    return next(m.value for m in page.markdown if m.value.startswith("A person checks"))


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
