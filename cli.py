"""Review one sample from the command line.

  python cli.py samples/1_typical                    # recorded answers from the model in config.toml
  python cli.py samples/1_typical --run qwen3_8b     # recorded answers from another model
  python cli.py samples/4_invalid --run planted      # the planted mistakes in samples/4_invalid
"""
import argparse
import json
from pathlib import Path

from checks import read_history, review
from readers import CONFIG, slug

ROOT = Path(__file__).resolve().parent
ICON = {"ACCEPT": "ok   ", "BLANK": "blank", "CHECK": "CHECK"}


def load_answers(folder, run):
    """The model's answer for each W-2 in a sample folder: {file name: parsed or None}."""
    if run == "planted":
        return json.loads((folder / "planted.json").read_text())["answers"]
    answers = {}
    for path in sorted((folder / "w2").glob("*.txt")):
        saved = ROOT / "runs" / run / path.resolve().relative_to(ROOT).with_suffix(".json")
        answers[path.name] = json.loads(saved.read_text())["parsed"] if saved.exists() else None
    return answers


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--run", default=slug(CONFIG["model"]["name"]))
    args = ap.parse_args()
    folder = Path(args.folder).resolve()
    history = read_history((ROOT / "history.csv").read_text())
    answers = load_answers(folder, args.run)
    total = flagged = held = 0
    for path in sorted((folder / "w2").glob("*.txt")):
        if path.name not in answers:
            continue
        result = review(path.read_text(), answers[path.name], history, file_key=path.name)
        print(f"\n== {path.name}  (layout: {result.layout})")
        for text in result.holds:
            print(f"   HELD: {text}")
        for f in result.figures:
            if f.status == "BLANK" and not f.quote:
                continue
            print(f"   {ICON[f.status]}  {f.name:<32} {str(f.value):<12} {f.why}")
        for text in result.notes:
            print(f"   note: {text}")
        for text in result.ask:
            print(f"   client: {text}")
        if result.holds or not result.figures:
            held += 1
            continue
        total += len(result.figures)
        flagged += len(result.to_check)
    print(f"\nA person checks {flagged} of {total} figures." + (f" {held} W-2(s) held." if held else ""))
