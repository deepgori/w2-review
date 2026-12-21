"""Decide, figure by figure, whether a person needs to check what the model read.

No AI here: the same inputs always give the same answer, and every decision says why.
  1. quote:        the quoted text is in the W-2, names the right box and shows the number,
                   and no box 12 line on the page was left out
  2. math:         the form's own math (Social Security and Medicare tax against wages)
  3. track record: how often this payroll layout's boxes were wrong when people checked,
                   plus a small random spot check so the record stays honest
  4. rules:        the tax year, valid box 12 codes, and this year's new tip and overtime codes
The model's own confidence is used too, but it is a weak signal.
"""
import csv
import io
import re
import hashlib
from dataclasses import dataclass, field

from settings import CONFIG

BOX_NAMES = {"1": "wages, tips, other comp", "2": "federal income tax", "3": "social security wages",
             "4": "social security tax", "5": "medicare wages", "6": "medicare tax", "7": "social security tips"}
LABELS = {"1": "Box 1 wages", "2": "Box 2 federal tax withheld", "3": "Box 3 Social Security wages",
          "4": "Box 4 Social Security tax", "5": "Box 5 Medicare wages", "6": "Box 6 Medicare tax",
          "7": "Box 7 Social Security tips"}
NEW_CODES = {"TP": "cash tips, used for the new tips deduction",
             "TT": "qualified overtime, used for the new overtime deduction",
             "TA": "employer contributions to a Trump account"}


@dataclass
class Figure:
    name: str                 # what a person sees, e.g. "Box 4 Social Security tax"
    track: str                # its track-record field: box1..box7, box12, box14b, tax_year, employer
    value: object
    quote: str | None
    confidence: float | None
    code: str | None = None   # box 12 only
    status: str = ""          # ACCEPT, BLANK or CHECK
    reasons: list = field(default_factory=list)   # (kind, text)

    def flag(self, kind, text):
        self.reasons.append((kind, text))

    @property
    def why(self):
        return "; ".join(text for _, text in self.reasons)


@dataclass
class Review:
    layout: str
    figures: list
    holds: list = field(default_factory=list)       # reasons the whole W-2 is held
    ask: list = field(default_factory=list)         # sentences for the client or employer
    notes: list = field(default_factory=list)       # for the preparer

    @property
    def to_check(self):
        return [f for f in self.figures if f.status == "CHECK"]


# ---------- helpers ----------

def clean(text):
    return " ".join(str(text or "").replace("\u201c", '"').replace("\u201d", '"').split()).lower()


def amounts_in(text):
    """Dollar amounts with cents. Box numbers and years don't count."""
    return [float(a.replace(",", "")) for a in re.findall(r"\d[\d,]*\.\d{2}", text or "")]


def number(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace("$", "").replace(",", "").strip())


def read_history(text):
    """Past checks per (layout, field): CSV with layout, field, checked, wrong."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = [c for c in ("layout", "field", "checked", "wrong") if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError("The history file is missing columns: " + ", ".join(missing))
    history = {}
    for line, row in enumerate(reader, start=2):
        try:
            checked, wrong = int(row["checked"]), int(row["wrong"])
        except ValueError:
            raise ValueError(f"Row {line}: checked and wrong must be whole numbers") from None
        if not 0 <= wrong <= checked:
            raise ValueError(f"Row {line}: wrong must be between 0 and checked")
        history[(row["layout"].strip(), row["field"].strip())] = (checked, wrong)
    return history


def figures_from(parsed):
    def fig(name, track, raw, code=None):
        if isinstance(raw, dict):
            return Figure(name, track, raw.get("value"), raw.get("quote"), raw.get("confidence"), code)
        return Figure(name, track, raw, None, None, code)      # the model skipped the quote
    figures = [fig("Tax year", "tax_year", parsed.get("tax_year")),
               fig("Employer", "employer", parsed.get("employer"))]
    boxes = parsed.get("boxes") if isinstance(parsed.get("boxes"), dict) else {}
    figures += [fig(LABELS[k], f"box{k}", boxes.get(k)) for k in "1234567"]
    for item in parsed.get("box12") or []:
        if isinstance(item, dict):
            code = str(item.get("code") or "").strip().upper()
            figures.append(Figure(f"Box 12 code {code}", "box12", item.get("amount"), item.get("quote"),
                                  item.get("confidence"), code))
    figures.append(fig("Box 14b occupation code", "box14b", parsed.get("box14b")))
    return figures


def layout_of(parsed, doc, history):
    """Who printed the form. Only trusted if the name is really on the page."""
    raw = parsed.get("prepared_by")
    value = raw.get("value") if isinstance(raw, dict) else raw
    if not value or clean(value) not in doc:
        return "unknown"
    for known in sorted({layout for layout, _ in history}):
        if clean(known) in clean(value):
            return known
    return str(value)


def amount_after(quote, label):
    """The amount printed right after a box's label on the same line of the quote, if there is one.
    On a line holding two boxes, like "1 Wages 90,000.00  2 Federal income tax 9,870.00", this is
    what tells box 1's number from box 2's."""
    for line in (quote or "").splitlines():
        found = re.search(rf"{re.escape(label)}[^\d|]*?(\d[\d,]*\.\d{{2}})", clean(line))
        if found:
            return float(found.group(1).replace(",", ""))
    return None


# ---------- the checks ----------

def check_quote(f, doc):
    quote = clean(f.quote)
    if f.value is None:                                   # a blank is a reading too
        if f.track == "box12":
            f.flag("quote", "a box 12 code with no amount")
        elif f.track.startswith("box") and f.track != "box14b":
            if amounts_in(quote):
                f.flag("quote", f"the quoted text shows {amounts_in(quote)[0]:,.2f} but the model left it blank")
            elif quote and quote in doc:
                after = doc[doc.find(quote) + len(quote):][:20]
                if re.match(r"\s*\$?\d[\d,]*\.\d{2}", after):
                    f.flag("quote", "there's an amount right after this label on the page")
        return
    if f.track == "employer":
        if clean(f.value) not in doc:
            f.flag("quote", "this employer name isn't in the W-2")
        return
    if not quote:
        f.flag("quote", "no quote, so it can't be traced to the page")
        return
    if quote not in doc:
        f.flag("quote", "the quoted text isn't in the W-2")
    if f.track == "tax_year":
        if str(f.value) not in quote:
            f.flag("quote", "the quote doesn't show this year")
        return
    if f.track == "box14b":
        if clean(f.value) not in quote:
            f.flag("quote", "the quote doesn't show this code")
        return
    try:
        value = number(f.value)
    except ValueError:
        f.flag("quote", f"{f.value!r} isn't a number")
        return
    shown = any(abs(a - value) < 0.005 for a in amounts_in(quote))
    if not shown:
        f.flag("quote", f"the quote doesn't show {value:,.2f}")
    if f.track == "box12":
        code = re.escape(f.code or "?")
        paired = amounts_in(" ".join(re.findall(rf"(?<![A-Za-z0-9]){code}:?\s+\$?(\d[\d,]*\.\d{{2}})",
                                                f.quote or "", re.I)))
        if not re.search(rf"\b{code}\b", f.quote or "", re.I):
            f.flag("quote", f"the quote doesn't show code {f.code}")
        elif shown and not any(abs(a - value) < 0.005 for a in paired):
            f.flag("quote", f"the quote doesn't show code {f.code} next to {value:,.2f}")
    elif BOX_NAMES[f.track[3:]] not in quote:
        f.flag("quote", f"the quote doesn't name box {f.track[3:]}")
    elif shown:
        after = amount_after(f.quote, BOX_NAMES[f.track[3:]])
        if after is not None and abs(after - value) > 0.005:
            f.flag("quote", f"the amount right after the box {f.track[3:]} label in the quote is {after:,.2f}")


def dropped_box12_lines(figures, text, cfg):
    """Box 12 lines on the page (a code right before an amount, like "D 5,790.00" or "Code D: 5,790.00")
    whose code the model never returned."""
    returned = {f.code for f in figures if f.track == "box12"}
    codes = "|".join(sorted(cfg["box12_codes"], key=len, reverse=True))      # DD before D
    dropped = []
    for code, amount in re.findall(rf"(?<![A-Za-z0-9])({codes}):?\s+\$?(\d[\d,]*\.\d{{2}})", text or ""):
        if code not in returned:
            returned.add(code)
            f = Figure(f"Box 12 code {code}", "box12", None, None, None, code)
            f.flag("quote", f"the W-2 shows {code} {amount} in box 12, but the model didn't read it")
            dropped.append(f)
    return dropped


def check_math(by, cfg, notes):
    def v(k):
        try:
            return number(by[f"box{k}"].value)
        except ValueError:
            return None
    tol, b1, b3, b4, b5, b6, b7 = cfg["tolerance"], v(1), v(3), v(4), v(5), v(6), v(7)

    def both(keys, text):
        for k in keys:
            by[f"box{k}"].flag("math", text)

    if b3 is None and b4 is None:
        if b5 is not None and b6 is not None:
            notes.append("No Social Security on this W-2 (boxes 3 and 4 are blank) but Medicare is there. "
                         "That's normal for jobs not covered by Social Security, such as many "
                         "California public school teachers.")
    elif b3 is None or b4 is None:
        both("34", "boxes 3 and 4 come as a pair, but only one has an amount")
    else:
        base = b3 + (b7 or 0)
        expected = round(cfg["ss_rate"] * min(base, cfg["ss_wage_base"]), 2)
        if abs(b4 - expected) > tol:
            both("34" + ("7" if b7 else ""), f"box 4 should be 6.2% of boxes 3 + 7 ({expected:,.2f}), "
                                             f"but reads {b4:,.2f}")
        if base > cfg["ss_wage_base"] + tol:
            both("3" + ("7" if b7 else ""), f"boxes 3 + 7 are over the {cfg['tax_year']} Social Security "
                                            f"limit of {cfg['ss_wage_base']:,}")
    if b5 is None and b6 is None:
        both("56", "boxes 5 and 6 are both blank, which is rare")
    elif b5 is None or b6 is None:
        both("56", "boxes 5 and 6 come as a pair, but only one has an amount")
    else:
        expected = round(cfg["medicare_rate"] * b5 + cfg["extra_medicare_rate"]
                         * max(0, b5 - cfg["extra_medicare_over"]), 2)
        if abs(b6 - expected) > tol:
            both("56", f"box 6 should be {expected:,.2f} (1.45% of box 5, plus 0.9% over "
                       f"{cfg['extra_medicare_over']:,}), but reads {b6:,.2f}")
    if b1 is not None and b5 is not None and b1 > b5 + tol:
        both("15", "box 1 is higher than box 5, which is unusual")


def check_rules(figures, by, cfg, holds, ask, notes, doc=""):
    employer = by["employer"].value if isinstance(by["employer"].value, str) else "the employer"
    try:
        year = int(float(str(by["tax_year"].value).strip()))       # 2026, "2026" or 2026.0
    except (ValueError, OverflowError):
        year = None
    if year is None:
        holds.append("the model didn't return a readable tax year")
    elif year != cfg["tax_year"]:
        holds.append(f"this W-2 is for {year}, and the return is for {cfg['tax_year']}")
        ask.append(f"The W-2 from {employer} is for {year}. Could you send the {cfg['tax_year']} one?")
    codes = []
    for f in figures:
        if f.track != "box12":
            continue
        if f.code not in cfg["box12_codes"]:
            f.flag("rules", f"{f.code or '(none)'} isn't a box 12 code")
        elif f.code in cfg["new_box12_codes"]:
            f.flag("rules", f"code {f.code} is new on {cfg['tax_year']} W-2s: {NEW_CODES.get(f.code, 'new code')}")
        codes.append(f.code)
    occupation_box = by["box14b"]
    if occupation_box.value is not None and not re.fullmatch(r"\d{3}([\s,/;]+\d{3})?", clean(occupation_box.value)):
        occupation_box.flag("rules", "occupation codes in box 14b are 3-digit numbers")
    if "TP" in codes:
        occupation = set(re.findall(r"\b\d{3}\b", clean(by["box14b"].value)))
        printed = re.search(r"occupation code.{0,15}?\b(\d{3})\b", doc)          # what the page itself shows
        if not occupation and printed:
            occupation_box.flag("rules", f"the W-2 shows occupation code {printed.group(1)}, but the model "
                                         "didn't read it")
        elif not occupation:
            ask.append(f"Your W-2 from {employer} shows tips (code TP) but no occupation code in box 14b. "
                       "Could you ask them for a corrected W-2 (Form W-2c)? We need the code to check the new "
                       "tips deduction.")
        elif occupation == {"000"}:
            notes.append("Box 14b is 000, so these tips aren't from a qualifying occupation and don't count "
                         "toward the tips deduction.")


def spot_check(key, rate):
    """A repeatable random pick: the same figure in the same file always gets the same answer."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < rate


def check_track_record(figures, layout, history, cfg, file_key):
    for f in figures:
        if f.track in ("tax_year", "employer"):
            continue
        checked, wrong = history.get((layout, f.track), (0, 0))
        if checked < cfg["min_reviews"]:
            f.flag("track", "no payroll company is printed, so there's no track record" if layout == "unknown"
                   else f"new payroll layout ({layout}): {checked} of {cfg['min_reviews']} reviews done")
        elif wrong / checked > cfg["max_error_rate"]:
            f.flag("track", f"{layout} {f.track.replace('box', 'box ')} was wrong {wrong} of {checked} times")
        elif not f.reasons and spot_check(f"{file_key}|{f.name}", cfg["spot_check_rate"]):
            f.flag("spot", f"random spot check ({cfg['spot_check_rate']:.0%}), so the track record stays honest")


def check_confidence(figures, cfg):
    for f in figures:
        if f.value is not None and f.confidence is not None:
            try:
                low = float(f.confidence) < cfg["min_confidence"]
            except (TypeError, ValueError):
                low = True
            if low:
                f.flag("confidence", f"the model's confidence is low ({f.confidence})")


def review(text, parsed, history, cfg=CONFIG, file_key="", use_history=True):
    """Every figure the model read, each marked ACCEPT, BLANK or CHECK with reasons."""
    doc = clean(text)
    if len(re.findall(r"[a-z]{3,}", doc)) < cfg["min_readable_words"]:
        return Review("unknown", [], ["the file has almost no readable text"],
                      ["We couldn't read one of the W-2s you uploaded. Could you send a clearer copy?"])
    if not isinstance(parsed, dict):
        return Review("unknown", [], ["the model's answer wasn't valid JSON, so nothing was read"])
    figures = figures_from(parsed)
    by = {f.track: f for f in figures if f.track != "box12"}
    layout = layout_of(parsed, doc, history)
    result = Review(layout, figures)
    for f in figures:
        check_quote(f, doc)
    figures[-1:-1] = dropped_box12_lines(figures, text, cfg)     # listed before box 14b
    check_math(by, cfg, result.notes)
    check_rules(figures, by, cfg, result.holds, result.ask, result.notes, doc)
    check_confidence(figures, cfg)
    if use_history:
        check_track_record(figures, layout, history, cfg, file_key)
    for f in figures:
        if result.holds and not f.reasons:
            f.flag("rules", result.holds[0])
        f.status = "CHECK" if f.reasons else ("BLANK" if f.value is None else "ACCEPT")
    return result
