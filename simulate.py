"""A stand-in reader for trying the checks where no model runs, such as the hosted demo.

This is not AI. For a W-2 made by make_w2s.make_one it returns the correct reading, quoting
the page the way a careful model would, then adds the mistakes you pick. Most are copied from
what Qwen3.5 4B and Qwen3 8B did on the test W-2s. The others are planted to test a check the
models never triggered. The app labels these readings as simulated.
"""
import re
from dataclasses import dataclass
from typing import Callable

from checks import number
from evaluate import is_wrong

NAMES = {"1": "wages, tips", "2": "federal income tax", "3": "social security wages",
         "4": "social security tax", "5": "medicare wages", "6": "medicare tax", "7": "social security tips"}
CONFIDENCE = 0.95          # the real models were 0.85 to 1.0 sure of their mistakes


def printed(amount):
    """The ways an amount is printed on our layouts: 5,790.00 or 5790.00."""
    return () if amount is None else (f"{amount:,.2f}", f"{amount:.2f}")


def money(amount):
    return "blank" if amount is None else f"{amount:,.2f}"


def careful_reading(text, truth):
    """The correct reading of a made-up W-2, each figure with the text it was read from."""
    lines = [line.strip() for line in text.splitlines()]

    def line_of(pattern, flags=re.I):
        return next((i for i, line in enumerate(lines) if re.search(pattern, line, flags)), None)

    def quote(i, shows=()):
        """Line i, plus the next line when the value is printed under its label (table layouts)."""
        if i is None:
            return None
        if shows and not any(s in lines[i] for s in shows) and i + 1 < len(lines) \
                and any(s in lines[i + 1] for s in shows):
            return lines[i] + "\n" + lines[i + 1]
        return lines[i]

    def fig(value, q):
        return {"value": value, "quote": q, "confidence": CONFIDENCE}

    def box12_line(code, amount):
        amounts = "|".join(re.escape(p) for p in printed(amount))
        return line_of(rf"(?<![A-Za-z0-9]){code}:?\s+\$?(?:{amounts})", 0)

    employer, printer, occupation = truth["employer"].split(",")[0], truth.get("prepared_by"), truth["box14b"]
    return {
        "tax_year": fig(truth["tax_year"], lines[0]),
        "employer": fig(employer, quote(line_of(re.escape(employer), 0))),
        "prepared_by": fig(printer, quote(line_of(re.escape(printer), 0))) if printer else fig(None, None),
        "boxes": {k: fig(v, quote(line_of(NAMES[k]), printed(v))) for k, v in truth["boxes"].items()},
        "box12": [{"code": code, "amount": amount, "quote": quote(box12_line(code, amount)),
                   "confidence": CONFIDENCE} for code, amount in truth["box12"]],
        "box14b": fig(occupation, quote(line_of("occupation code"), (occupation,) if occupation else ())),
    }


# ---------- mistakes: each changes the reading and says what it did, or returns None if it can't ----------

LOOKALIKE = {"TT": "T", "TP": "D", "DD": "D"}       # how Qwen3.5 4B read these codes


def untouched(reading, truth):
    """Box 12 lines no other mistake has changed yet."""
    return [item for item, (code, _) in zip(reading["box12"], truth["box12"]) if item["code"] == code]


def lookalike_code(reading, truth, text):
    for item in untouched(reading, truth):
        if item["code"] in LOOKALIKE:
            old, item["code"] = item["code"], LOOKALIKE[item["code"]]
            return f"read code {old} as {item['code']}, with a quote that shows {old}"
    return None


def code_from_label(reading, truth, text):
    free = untouched(reading, truth)
    for i, item in enumerate(reading["box12"][:2]):
        if any(item is f for f in free):
            old, item["code"] = item["code"], "AB"[i]
            return f"read code {old} as {item['code']}, the letter in its line label 12{'ab'[i]}"
    return None


def drop_line(reading, truth, text):
    free = untouched(reading, truth)
    if not free:
        return None
    i = next(i for i, line in enumerate(reading["box12"]) if line is free[-1])
    code, amount = truth["box12"][i]
    del reading["box12"][i]
    return f"left out the box 12 line {code} {money(amount)}"


def junk_in_box14b(reading, truth, text):
    label = re.search(r"(Treasury tipped|Tipped) occupation code", text)
    value = label.group(0) if label else "Employee copy" if "Employee copy" in text else "W-2"
    line = next(line.strip() for line in text.splitlines() if value in line)
    reading["box14b"] = {"value": value, "quote": line, "confidence": CONFIDENCE}
    return f"put \"{value}\" in box 14b"


def swap_digits(reading, truth, text):
    for k in "42":
        figure = reading["boxes"][k]
        digits = f"{figure['value']:.2f}" if figure["value"] else ""
        for i in range(len(digits) - 1):
            a, b = digits[i], digits[i + 1]
            if a.isdigit() and b.isdigit() and a != b and not (i == 0 and b == "0"):
                old, figure["value"] = figure["value"], float(digits[:i] + b + a + digits[i + 2:])
                return f"read box {k} as {money(figure['value'])} instead of {money(old)}"
    return None


def made_up_quote(reading, truth, text):
    figure = reading["boxes"]["2"]
    if figure["value"] is None or not figure["quote"]:
        return None
    new = round(figure["value"] + 900, 2)
    for was, now in zip(printed(figure["value"]), printed(new)):
        quote, found = re.subn(rf"(?<![\d,]){re.escape(was)}", now, figure["quote"], count=1)
        if found:
            figure.update(value=new, quote=quote)
            return f"read box 2 as {money(new)} and quoted the page as if it said so"
    return None


def next_box(reading, truth, text):
    figure, box2 = reading["boxes"]["1"], truth["boxes"]["2"]
    if figure["value"] is None or box2 is None or box2 == figure["value"]:
        return None
    figure["value"] = box2
    return f"read box 1 as {money(box2)}, which is box 2's amount, with box 1's real quote"


@dataclass
class Mistake:
    label: str
    source: str               # the model that made it on the test W-2s, or "planted"
    make: Callable            # (reading, truth, text) -> what it did, or None if this W-2 has no place for it
    can_slip: str = ""        # when the checks can miss it, and why


MISTAKES = {
    "lookalike": Mistake("Look-alike box 12 code: TT read as T, TP or DD as D", "Qwen3.5 4B", lookalike_code),
    "label": Mistake("Code taken from the line label: 12a read as code A", "Qwen3 8B", code_from_label),
    "dropped": Mistake("A box 12 line left out", "Qwen3.5 4B", drop_line),
    "box14b": Mistake("Label or other text put in box 14b", "both models", junk_in_box14b),
    "digits": Mistake("Two digits swapped in box 4 (box 2 if box 4 is blank)", "planted", swap_digits),
    "made_up": Mistake("Box 2 misread, with a made-up quote to match", "planted", made_up_quote),
    "next_box": Mistake(
        "Box 1 given box 2's amount, with box 1's real quote", "planted", next_box,
        "TipTrack prints three labels in one row and their amounts in the next, so box 1's quote shows all "
        "three amounts and the quote check can't tell which one is box 1's. The form's math doesn't use "
        "box 1. Only the track record catches it: TipTrack is a new layout, so a person checks every figure. "
        "This is the kind of mistake the track record is for."),
}


def simulated_reading(text, truth, picked):
    """The correct reading plus the picked mistakes, and what each mistake did (None: no place for it)."""
    reading = careful_reading(text, truth)
    return reading, [(key, MISTAKES[key].make(reading, truth, text)) for key in MISTAKES if key in picked]


def same_amount(f, truth):
    """For a box 12 code that isn't on the W-2: the code printed with the same amount, if any."""
    try:
        value = number(f.value)
    except ValueError:
        value = None
    code = next((c for c, a in truth["box12"] if value is not None and abs(a - value) < 0.005), None)
    return f"code {code}" if code else "no such line"


def answer_key(figures, truth):
    """For each figure: the right answer and whether the reading was wrong (None: not graded).
    Also the box 12 lines on the W-2 that no figure covers, which nothing flagged."""
    left = [tuple(line) for line in truth["box12"]]
    key = []
    for f in figures:
        if f.track == "employer":
            key.append(("", None))
            continue
        if f.track == "box12":
            amount = next((a for code, a in left if code == f.code), None)
            right = money(amount) if amount is not None else same_amount(f, truth)
        elif f.track == "box14b":
            right = truth["box14b"] or "blank"
        elif f.track == "tax_year":
            right = str(truth["tax_year"])
        else:
            right = money(truth["boxes"][f.track[3:]])
        key.append((right, is_wrong(f, truth, left)))
    return key, left
