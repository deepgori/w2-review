import copy
import json
import re
from pathlib import Path

import pytest

from checks import CONFIG, read_history, review, spot_check
from evaluate import is_wrong
from readers import parse, read_w2

ROOT = Path(__file__).resolve().parent.parent
HISTORY = read_history((ROOT / "history.csv").read_text())
SAMPLE_TRUTH = json.loads((ROOT / "samples/answers.json").read_text())
TEST_TRUTH = json.loads((ROOT / "testset/answers.json").read_text())
NAMES = {"1": "wages, tips", "2": "federal income tax", "3": "social security wages", "4": "social security tax",
         "5": "medicare wages", "6": "medicare tax", "7": "social security tips"}


def perfect(text, truth):
    """A correct reading with real quotes, like a careful model would give."""
    lines = [line.strip() for line in text.splitlines()]

    def line_with(pattern):
        return next((line for line in lines if re.search(pattern, line, re.I)), None)

    def fig(value, quote):
        return {"value": value, "quote": quote, "confidence": 0.95}

    return {
        "tax_year": fig(truth["tax_year"], lines[0]),
        "employer": fig(truth["employer"].split(",")[0], line_with("employer")),
        "prepared_by": fig(truth["prepared_by"], lines[-1]) if truth["prepared_by"] else fig(None, None),
        "boxes": {k: fig(truth["boxes"][k], line_with(NAMES[k])) for k in "1234567"},
        "box12": [{"code": c, "amount": a, "quote": line_with(rf"\b{c}\b.*{a:,.2f}"), "confidence": 0.95}
                  for c, a in truth["box12"]],
        "box14b": fig(truth["box14b"], line_with("occupation code") if truth["box14b"] else None)}


def sample(name):
    path = ROOT / "samples" / name
    truth = SAMPLE_TRUTH[name]
    return path.read_text(), perfect(path.read_text(), truth)


def run(text, parsed, **kw):
    result = review(text, parsed, HISTORY, file_key="test", **kw)
    return result, {f.name: f for f in result.figures}


def kinds(figure):
    return {kind for kind, _ in figure.reasons}


# ---------- a correct reading ----------

def test_correct_reading_from_a_trusted_layout_needs_no_person():
    result, _ = run(*sample("1_typical/w2/brightline.txt"))
    assert result.layout == "Northwind Payroll"
    assert not result.to_check and not result.holds


def test_high_earner_math_uses_the_wage_limit_and_extra_medicare():
    text = (ROOT / "testset/03_northwind.txt").read_text()
    truth = TEST_TRUTH["03_northwind.txt"]
    assert truth["boxes"]["3"] == 184500 and truth["boxes"]["5"] > 200000
    _, figs = run(text, perfect(text, truth))
    assert not any("math" in kinds(f) for f in figs.values())


# ---------- reading mistakes ----------

def test_swapped_digits_are_caught_by_quote_and_math():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["boxes"]["4"] = {"value": 5850.0, "quote": "4 Social security tax withheld  5,850.00", "confidence": 0.99}
    _, figs = run(text, parsed)
    assert {"quote", "math"} <= kinds(figs["Box 4 Social Security tax"])
    assert figs["Box 3 Social Security wages"].status == "CHECK"        # the pair doesn't fit


def test_value_that_isnt_in_its_own_quote():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["boxes"]["1"]["value"] = 48210.0
    _, figs = run(text, parsed)
    assert "doesn't show 48,210.00" in figs["Box 1 wages"].why


def test_blank_box_whose_quote_shows_a_number():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["boxes"]["2"]["value"] = None                                   # real Qwen3 8B mistake
    _, figs = run(text, parsed)
    assert "left it blank" in figs["Box 2 federal tax withheld"].why


def test_box_12_line_the_model_dropped_is_flagged():
    text, parsed = sample("2_new_2026_codes/w2/cafe_solana.txt")
    parsed["box12"] = [e for e in parsed["box12"] if e["code"] != "TT"]   # real Qwen3.5 4B mistake
    _, figs = run(text, parsed)
    assert figs["Box 12 code TT"].status == "CHECK"
    assert "shows TT 1,150.00 in box 12, but the model didn't read it" in figs["Box 12 code TT"].why


def test_correct_readings_never_report_a_dropped_line():
    files = [(ROOT / "samples" / k, v) for k, v in SAMPLE_TRUTH.items()]
    files += [(ROOT / "testset" / k, v) for k, v in TEST_TRUTH.items()]
    for path, truth in files:
        if truth is None:
            continue
        text = path.read_text()
        result, _ = run(text, perfect(text, truth))
        assert not [f.name for f in result.figures if "didn't read it" in f.why], path.name


def test_line_label_read_as_a_box_12_code():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["box12"][0]["code"] = "12a"                                     # real Qwen3 8B mistake
    _, figs = run(text, parsed)
    assert "isn't a box 12 code" in figs["Box 12 code 12A"].why


def test_quote_that_names_the_wrong_box():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["boxes"]["1"] = dict(parsed["boxes"]["5"])                      # box 5's line used for box 1
    _, figs = run(text, parsed)
    assert "doesn't name box 1" in figs["Box 1 wages"].why


# ---------- real exceptions and this year's rules ----------

def test_teacher_without_social_security_is_normal():
    result, figs = run(*sample("3_teacher/w2/riverbend_usd.txt"))
    assert not result.to_check
    assert figs["Box 3 Social Security wages"].status == "BLANK"
    assert "not covered by Social Security" in result.notes[0]


def test_model_filling_the_teachers_blank_boxes_is_caught():
    text, parsed = sample("3_teacher/w2/riverbend_usd.txt")
    parsed["boxes"]["3"] = {"value": 70400.0, "quote": "Box 3 - Social security wages: 70,400.00", "confidence": 0.9}
    parsed["boxes"]["4"] = {"value": 4364.8, "quote": "Box 4 - Social security tax withheld: 4,364.80", "confidence": 0.9}
    _, figs = run(text, parsed)
    assert "isn't in the W-2" in figs["Box 3 Social Security wages"].why   # the math even fits; the quote doesn't


def test_new_tip_codes_and_missing_occupation_code():
    text, parsed = sample("2_new_2026_codes/w2/cafe_solana.txt")
    result, figs = run(text, parsed)
    assert "new on 2026 W-2s" in figs["Box 12 code TP"].why
    assert "new payroll layout (TipTrack Payroll)" in figs["Box 1 wages"].why
    assert any("corrected W-2" in a for a in result.ask)


def test_occupation_code_000_means_tips_dont_qualify():
    text, parsed = sample("2_new_2026_codes/w2/cafe_solana.txt")
    parsed["box14b"] = {"value": "000", "quote": "000", "confidence": 0.9}
    result, _ = run(text + "\n000\n", parsed)
    assert any("000" in n for n in result.notes) and not any("corrected W-2" in a for a in result.ask)


def test_label_read_as_the_occupation_code():
    text, parsed = sample("2_new_2026_codes/w2/cafe_solana.txt")
    parsed["box14b"] = {"value": "Tipped occupation code", "quote": "14b Tipped occupation code", "confidence": 0.9}
    _, figs = run(text, parsed)                                            # real Qwen3.5 4B mistake
    assert "3-digit numbers" in figs["Box 14b occupation code"].why


def test_layout_with_a_bad_box_12_record_keeps_being_checked():
    _, figs = run(*sample("1_typical/w2/lumen_books.txt"))
    assert "wrong 4 of 120 times" in figs["Box 12 code W"].why


def test_no_payroll_company_means_no_track_record():
    text = (ROOT / "testset/19_plain.txt").read_text()
    truth = TEST_TRUTH["19_plain.txt"]
    parsed = {"tax_year": {"value": 2026, "quote": "2026 Form W-2", "confidence": 0.9},
              "boxes": {"1": {"value": truth["boxes"]["1"], "quote": text.splitlines()[3], "confidence": 0.9}}}
    result, figs = run(text, parsed)
    assert result.layout == "unknown"
    assert "no track record" in figs["Box 1 wages"].why


# ---------- whole-W-2 problems ----------

def test_last_years_w2_is_held():
    text = (ROOT / "samples/4_invalid/w2/last_year.txt").read_text()
    result, _ = run(text, perfect(text, SAMPLE_TRUTH["4_invalid/w2/last_year.txt"]))
    assert "for 2025" in result.holds[0] and "2026 one" in result.ask[0]
    assert all(f.status == "CHECK" for f in result.figures)


def test_unreadable_scan_and_broken_answer_are_held():
    scan = (ROOT / "samples/4_invalid/w2/scan_0412.txt").read_text()
    assert "no readable text" in run(scan, {})[0].holds[0]
    text, _ = sample("1_typical/w2/brightline.txt")
    assert "wasn't valid JSON" in run(text, None)[0].holds[0]


def test_numbers_wrapped_in_objects_go_to_a_person():
    text, parsed = sample("1_typical/w2/brightline.txt")
    parsed["tax_year"]["value"] = {"year": 2026}                # real Qwen3 8B answer shape, prompt v2
    for figure in parsed["boxes"].values():
        figure["value"] = {"amount": figure["value"]}
    result, figs = run(text, parsed)
    assert result.holds == ["the model didn't return a readable tax year"]
    assert all(f.status == "CHECK" for f in result.figures)
    assert not any("{" in line for line in result.holds + result.ask)


def test_planted_mistakes_are_all_caught():
    planted = json.loads((ROOT / "samples/4_invalid/planted.json").read_text())["answers"]
    text = (ROOT / "samples/4_invalid/w2/bayside.txt").read_text()
    _, figs = run(text, planted["bayside.txt"])
    for name in ["Employer", "Box 1 wages", "Box 2 federal tax withheld", "Box 4 Social Security tax",
                 "Box 12 code 12A"]:
        assert figs[name].status == "CHECK", name


def test_without_history_only_content_checks_run():
    _, figs = run(*sample("1_typical/w2/lumen_books.txt"), use_history=False)
    assert figs["Box 12 code W"].status == "ACCEPT"


# ---------- inputs and helpers ----------

def test_history_file_is_validated():
    with pytest.raises(ValueError, match="missing columns"):
        read_history("layout,field\nA,box1\n")
    with pytest.raises(ValueError, match="between 0 and checked"):
        read_history("layout,field,checked,wrong\nA,box1,5,9\n")


def test_model_answers_are_parsed_even_with_code_fences():
    assert parse('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse("not json") is None


def test_unknown_provider_is_refused():
    with pytest.raises(ValueError, match="Unknown provider"):
        read_w2("text", {**CONFIG["model"], "provider": "nope"})


def test_spot_checks_are_repeatable_and_rare():
    picks = [spot_check(f"file{i}|Box 1", 0.02) for i in range(5000)]
    assert picks == [spot_check(f"file{i}|Box 1", 0.02) for i in range(5000)]
    assert 0.01 < sum(picks) / 5000 < 0.03


def test_grading_matches_box_12_entries_once():
    truth = copy.deepcopy(SAMPLE_TRUTH["1_typical/w2/brightline.txt"])
    _, figs = run(*sample("1_typical/w2/brightline.txt"))
    left = [tuple(x) for x in truth["box12"]]
    assert not is_wrong(figs["Box 12 code D"], truth, left) and len(left) == 1
