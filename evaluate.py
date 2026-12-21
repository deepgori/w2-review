"""Report card: the reading mistakes each model made, and how many the checks caught.

  python evaluate.py          # every model with recorded answers in runs/

Compares each model's recorded answers on the 20 test W-2s with testset/answers.json,
then compares three ways of choosing what a person checks:
  - all checks (quote, math, rules, track record, spot checks, confidence)
  - the same without the track record (a firm that has no history yet)
  - only the model's own confidence below the cut-off
Writes the tables to EVAL_RESULTS.md.
"""
import json
from collections import Counter
from pathlib import Path

from checks import CONFIG, clean, number, read_history, review

ROOT = Path(__file__).resolve().parent
KINDS = ["quote", "math", "rules", "track", "spot", "confidence"]


def is_wrong(f, truth, box12_left):
    """True if the model's reading of this figure doesn't match the answer key."""
    try:
        if f.track in ("box1", "box2", "box3", "box4", "box5", "box6", "box7"):
            read, true = number(f.value), truth["boxes"][f.track[3:]]
            return (read is None) != (true is None) or (read is not None and abs(read - true) > 0.005)
        if f.track == "box12":
            amount = number(f.value)
            for i, (code, true_amount) in enumerate(box12_left):
                if code == f.code:
                    box12_left.pop(i)
                    return amount is None or abs(amount - true_amount) > 0.005
            return True
        if f.track == "box14b":
            return (clean(f.value) or None) != (clean(truth["box14b"]) or None)
        if f.track == "tax_year":
            return int(str(f.value)) != truth["tax_year"]
    except (TypeError, ValueError):
        return True
    return False                                        # employer isn't graded


def grade(model):
    history = read_history((ROOT / "history.csv").read_text())
    truths = json.loads((ROOT / "testset/answers.json").read_text())
    rows = {"all": Counter(), "no_history": Counter(), "confidence": Counter()}
    caught_by, missed, left_out, seconds = Counter(), [], [], []
    for name, truth in truths.items():
        text = (ROOT / "testset" / name).read_text()
        saved = json.loads((ROOT / "runs" / model / "testset" / name.replace(".txt", ".json")).read_text())
        seconds.append(saved.get("seconds") or 0)
        for mode in ("all", "no_history"):
            result = review(text, saved["parsed"], history, file_key=name, use_history=(mode == "all"))
            c = rows[mode]
            if not result.figures:                      # nothing usable: the whole W-2 goes to a person
                c["unusable"] += 1
                continue
            left = [tuple(x) for x in truth["box12"]]
            for f in result.figures:
                if f.track == "employer":
                    continue
                wrong, flagged = is_wrong(f, truth, left), f.status == "CHECK"
                c["figures"] += 1
                c["wrong"] += wrong
                c["flagged"] += flagged
                c["caught"] += wrong and flagged
                c["extra"] += flagged and not wrong
                if mode == "all":
                    c["dropped_found"] += any("didn't read it" in text for _, text in f.reasons)
                    low = f.value is not None and any(k == "confidence" for k, _ in f.reasons)
                    conf = rows["confidence"]
                    conf["figures"] += 1
                    conf["wrong"] += wrong
                    conf["flagged"] += low
                    conf["caught"] += wrong and low
                    conf["extra"] += low and not wrong
                    if wrong and flagged:
                        caught_by.update({k for k, _ in f.reasons})
                    if wrong and not flagged:
                        missed.append(f"{name} {f.name}: read {f.value!r}")
            if mode == "all" and left:
                busy = bool(result.to_check)
                left_out += [f"{name} box 12 {code} {amount:,.2f} (W-2 already had figures for a person: "
                             f"{'yes' if busy else 'no'})" for code, amount in left]
    return rows, caught_by, missed, left_out, seconds


def table(model, rows):
    out = []
    for mode, label in [("all", "All checks"), ("no_history", "Without track record"),
                        ("confidence", "Confidence only")]:
        c = rows[mode]
        share = c["flagged"] / c["figures"] if c["figures"] else 0
        out.append(f"| {model} | {label} | {c['figures']} | {c['wrong']} | {c['caught']} of {c['wrong']} | "
                   f"{c['flagged']} ({share:.0%}) | {c['extra']} |")
    return out


if __name__ == "__main__":
    models = sorted(p.name for p in (ROOT / "runs").iterdir()
                    if (p / "testset").exists() and len(list((p / "testset").glob("*.json"))) == 20)
    lines = ["# Report card on the 20 test W-2s", "",
             "Synthetic W-2s in five payroll layouts, read by real open-weight models: Qwen3.5 4B and Qwen3 8B "
             "running locally through Ollama, and gpt-oss-20b on Groq's free tier. Their answers are saved in runs/. Mistakes are counted against "
             "testset/answers.json.", "",
             "| Model | How figures are chosen for a person | Figures | Misread | Misreads caught | "
             "Sent to a person | Correct but sent anyway |", "|---|---|---|---|---|---|---|"]
    details = []
    for model in models:
        rows, caught_by, missed, left_out, seconds = grade(model)
        lines += table(model, rows)
        details += [f"", f"## {model}", f"- Average time per W-2: {sum(seconds) / len(seconds):.0f} seconds",
                    f"- W-2s with no usable answer (all sent to a person): {rows['all']['unusable']}",
                    "- Misreads caught, by check: " + (", ".join(f"{k} {caught_by[k]}" for k in KINDS
                                                         if caught_by[k]) or "none"),
                    "- Misreads the checks missed: " + ("; ".join(missed) or "none"),
                    f"- Box 12 lines the model left out that the page check found: {rows['all']['dropped_found']}",
                    "- Box 12 lines the model left out that nothing found: " + ("; ".join(left_out) or "none")]
    report = "\n".join(lines + details) + "\n"
    (ROOT / "EVAL_RESULTS.md").write_text(report)
    print(report)
