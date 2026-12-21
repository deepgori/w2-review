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


def test_make_a_new_w2_catches_the_default_mistake():
    page = AppTest.from_file(APP, default_timeout=60).run()
    assert not page.exception
    assert any("The checks sent 2 of 2 to a person" in m.value for m in page.markdown)


def test_make_a_new_w2_explains_the_mistake_only_the_track_record_catches():
    page = AppTest.from_file(APP, default_timeout=60).run()
    page.selectbox(key="make_kind").select_index(1).run()              # restaurant server on TipTrack
    page.checkbox(key="make_mistake|next_box").check().run()
    assert not page.exception and not any("Missed" in e.value for e in page.error)
    page.checkbox(key="make_track").uncheck().run()
    assert any("Missed: Box 1 wages" in e.value and "track record" in e.value for e in page.error)


def test_make_a_new_w2_refuses_impossible_numbers():
    page = AppTest.from_file(APP, default_timeout=60).run()
    tips = next(n for n in page.number_input if n.key and n.key.endswith("|tips"))
    tips.set_value(1_900_000.0).run()
    assert not page.exception
    assert any("can't be more than" in e.value for e in page.error)
