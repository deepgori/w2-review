"""The W-2 maker and the simulated reader behind the app's "Make a new W-2" tab."""
from pathlib import Path

import pytest

from checks import read_history, review
from make_w2s import KINDS, LAYOUTS, make_one, numbers
from simulate import MISTAKES, answer_key, careful_reading, simulated_reading
from w2_pdf import text_of, to_pdf

ROOT = Path(__file__).resolve().parent.parent
HISTORY = read_history((ROOT / "history.csv").read_text())
# Every case runs twice: the W-2's text as typed, and the text pulled back out of its PDF (what the app reads).
CASES = [(kind, layout, year, via) for kind in KINDS for layout in LAYOUTS for year in (2026, 2025)
         for via in ("text", "pdf")]


def made(kind, layout, year=2026, seed=1, via="text", **change):
    text, truth = make_one(kind, layout, {**numbers(kind, seed), **change}, year, seed)
    return (text_of(to_pdf(text)) if via == "pdf" else text), truth


def graded(text, truth, reading, use_history=True):
    """The review, the figures the reading got wrong, and box 12 lines no figure covers."""
    result = review(text, reading, HISTORY, file_key="made", use_history=use_history)
    key, left = answer_key(result.figures, truth)
    return result, [f for f, (_, wrong) in zip(result.figures, key) if wrong], left


@pytest.mark.parametrize("kind,layout,year,via", CASES)
def test_a_correct_reading_passes_the_content_checks(kind, layout, year, via):
    text, truth = made(kind, layout, year, via=via)
    result, wrong, left = graded(text, truth, careful_reading(text, truth), use_history=False)
    assert not wrong and not left
    flagged = {f.name for f in result.figures if {"quote", "math"} & {k for k, _ in f.reasons}}
    if (kind, layout) == ("teacher", "tiptrack"):      # known false alarm: blank boxes 3 and 4 sit in table rows
        assert flagged <= {"Box 3 Social Security wages", "Box 4 Social Security tax"}
    else:
        assert not flagged


@pytest.mark.parametrize("mistake", [m for m in MISTAKES if m != "next_box"])
def test_each_mistake_is_caught_on_every_kind_of_w2(mistake):
    tried = 0
    for kind, layout, year, via in CASES:
        text, truth = made(kind, layout, year, via=via)
        reading, done = simulated_reading(text, truth, [mistake])
        if done[0][1] is None:                         # no place for it on this W-2
            continue
        for use_history in (True, False):
            tried += 1
            _, wrong, left = graded(text, truth, reading, use_history)
            assert wrong and not left, (kind, layout)
            assert [f.name for f in wrong if f.status != "CHECK"] == [], (kind, layout, use_history)
    assert tried


def test_all_mistakes_at_once_are_caught_with_the_track_record():
    for kind, layout, year, via in CASES:
        text, truth = made(kind, layout, year, via=via)
        reading, _ = simulated_reading(text, truth, list(MISTAKES))
        _, wrong, left = graded(text, truth, reading)
        assert wrong and not left and all(f.status == "CHECK" for f in wrong), (kind, layout)


@pytest.mark.parametrize("via", ["text", "pdf"])
def test_a_number_from_the_next_column_needs_the_track_record_on_tiptrack(via):
    for layout in LAYOUTS:
        text, truth = made("office", layout, via=via)
        reading, _ = simulated_reading(text, truth, ["next_box"])
        for use_history in (True, False):
            _, wrong, _ = graded(text, truth, reading, use_history)
            caught_by = {kind for kind, _ in next(f for f in wrong if f.name == "Box 1 wages").reasons}
            if layout == "tiptrack":                   # labels in one row, amounts in the next
                assert caught_by == ({"track"} if use_history else set())
            else:
                assert "quote" in caught_by, layout


def test_on_a_two_box_line_the_number_must_follow_its_own_label():
    text, truth = made("office", "summit")
    reading, _ = simulated_reading(text, truth, ["next_box"])
    _, wrong, _ = graded(text, truth, reading, use_history=False)
    assert "right after the box 1 label" in wrong[0].why


def test_look_alike_code_on_a_shared_line_is_caught_by_the_quote():
    text, truth = made("office", "summit")              # "12a D 7,386.40    12b DD 9,600.00" on one line
    reading, done = simulated_reading(text, truth, ["lookalike"])
    assert done[0][1].startswith("read code DD as D")
    _, wrong, _ = graded(text, truth, reading, use_history=False)
    assert "doesn't show code D next to" in next(f for f in wrong if f.value is not None).why


def test_dropped_line_is_found_when_the_code_has_a_colon():
    text, truth = made("teacher", "county", retirement=2400.0)
    assert "Code E: 2,400.00" in text
    reading, _ = simulated_reading(text, truth, ["dropped"])
    _, wrong, _ = graded(text, truth, reading, use_history=False)
    assert "shows E 2,400.00 in box 12, but the model didn't read it" in wrong[0].why


def test_occupation_code_on_the_page_means_no_wrong_message_to_the_client():
    text, truth = made("server", "northwind")
    reading, _ = simulated_reading(text, truth, ["box14b"])
    result, wrong, _ = graded(text, truth, reading)
    assert not result.ask and "shows occupation code 102" in wrong[0].why
    reading = careful_reading(text, truth)
    reading["box14b"] = {"value": None, "quote": None, "confidence": 0.95}   # left blank, but printed
    result, wrong, _ = graded(text, truth, reading)
    assert not result.ask and wrong[0].status == "CHECK"


def test_answer_key_names_the_code_a_misread_line_really_has():
    text, truth = made("server", "tiptrack")
    reading, _ = simulated_reading(text, truth, ["lookalike"])
    result = review(text, reading, HISTORY, file_key="made")
    key, _ = answer_key(result.figures, truth)
    rights = {f.name: right for f, (right, _) in zip(result.figures, key)}
    assert rights["Box 12 code D"] == "code TP"


def test_same_seed_same_w2_and_new_numbers_differ():
    assert made("server", "tiptrack", seed=3) == made("server", "tiptrack", seed=3)
    assert made("server", "tiptrack", seed=3)[0] != made("server", "tiptrack", seed=4)[0]


def test_impossible_amounts_are_refused_in_plain_words():
    with pytest.raises(ValueError, match="can't be more than"):
        made("server", "tiptrack", tips=999999.0)
    with pytest.raises(ValueError, match="four box 12 lines"):
        made("office", "northwind", hsa=100.0, tips=100.0, overtime=100.0)
