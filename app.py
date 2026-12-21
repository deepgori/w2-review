"""Which numbers on this W-2 need a person? Run: streamlit run app.py"""
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from checks import CONFIG, read_history, review
from cli import load_answers
from readers import PROMPT_VERSION, read_w2

ROOT = Path(__file__).resolve().parent
SAMPLES = sorted(p for p in (ROOT / "samples").iterdir() if p.is_dir())
ABOUT = {
    "1_typical": "Alex has two jobs. Both W-2s come from payroll layouts the firm has checked hundreds of times.",
    "2_new_2026_codes": "A restaurant server's W-2 from a payroll layout never seen before, with the new 2026 "
                        "codes for tips and overtime. Box 14b, the tipped occupation code, is blank on the form.",
    "3_teacher": "A California teacher. Boxes 3 and 4 are blank because the job isn't covered by Social "
                 "Security, so the usual math doesn't apply.",
    "4_invalid": "Last year's W-2, an unreadable scan, and a W-2 read with mistakes planted by hand."}
RUN_NAMES = {"qwen3.5_4b": "Qwen3.5 4B (recorded)", "qwen3_8b": "Qwen3 8B (recorded)",
             "planted": "Planted mistakes (by hand)", "live": "Live model from config.toml"}
ICON = {"ACCEPT": "✅ accepted", "BLANK": "➖ blank", "CHECK": "🟡 check"}


def rows_height(n):
    """Pixel height that shows every row of a table without scrolling."""
    return 35 * (n + 1) + 3


def shown(f):
    if f.value is None:
        return ""
    if f.track.startswith("box") and f.track != "box14b":
        try:
            return f"{float(f.value):,.2f}"
        except (TypeError, ValueError):
            pass
    return str(f.value)


def live_model_ready():
    cfg = CONFIG["model"]
    if cfg["provider"] != "ollama":
        return bool(cfg.get("api_key_env") and os.getenv(cfg["api_key_env"]))
    try:
        urllib.request.urlopen(cfg["base_url"].rstrip("/") + "/api/tags", timeout=1)
        return True
    except OSError:
        return False


st.set_page_config(page_title="W-2 review", layout="wide")
st.title("Which numbers on this W-2 need a person?")
st.caption("An AI model reads each W-2 and quotes what it read. Code checks every number against the "
           "quote, the form's own math, the payroll layout's track record and this year's rules. A person "
           "checks only what's flagged. All W-2s are made up. Not tax advice.")
with st.expander("New here? How to read this page", expanded=True):
    st.markdown(
        "- Pick a client. Every number the model read gets a decision: ✅ **accepted**, with the checks it "
        "passed, or 🟡 **check**, with the reason a person should look.\n"
        "- Suggested order: **typical** (the everyday case), **new 2026 codes** (real mistakes by the model, "
        "each caught), **teacher** (unusual but valid, so no false alarm), **invalid** (last year's W-2, an "
        "unreadable scan, and mistakes planted by hand).\n"
        "- Switch *Whose reading to check* to compare two models on the same W-2.\n"
        "- The report card at the bottom shows how the checks did on 20 test W-2s with known answers.")

sample = st.selectbox("Client (synthetic)", SAMPLES,
                      format_func=lambda p: p.name.split("_", 1)[1].replace("_", " "))
st.markdown(ABOUT.get(sample.name, ""))
runs = [p.name for p in sorted((ROOT / "runs").iterdir()) if (p / "samples" / sample.name).exists()] \
    if (ROOT / "runs").exists() else []
runs += ["planted"] if (sample / "planted.json").exists() else []
runs += ["live"] if live_model_ready() else []
run = st.radio("Whose reading to check", runs, format_func=lambda r: RUN_NAMES.get(r, r), horizontal=True)
if run is None:
    st.error("No recorded model answers found. Run: python run_model.py")
    st.stop()

if run == "live":
    cache = st.session_state.setdefault("live", {})
    answers = {}
    for path in sorted((sample / "w2").glob("*.txt")):
        key = (str(path), CONFIG["model"]["name"])
        if key not in cache:
            with st.spinner(f"{CONFIG['model']['name']} is reading {path.name}..."):
                try:
                    cache[key] = read_w2(path.read_text())["parsed"]
                except Exception as e:
                    st.error(f"The model call failed ({type(e).__name__}). Nothing was guessed.")
                    st.stop()
        answers[path.name] = cache[key]
    meta = {"model": CONFIG["model"]["name"], "prompt_version": PROMPT_VERSION, "recorded_at": "live"}
elif run == "planted":
    answers = load_answers(sample, run)
    meta = {"model": "none: planted by hand", "prompt_version": None, "recorded_at": None}
    st.caption(json.loads((sample / "planted.json").read_text())["note"])
else:
    answers = load_answers(sample, run)
    saved = next((ROOT / "runs" / run / "samples" / sample.name).rglob("*.json"))
    meta = {k: json.loads(saved.read_text()).get(k) for k in ("model", "prompt_version", "recorded_at")}
    st.caption(f"Recorded answers from {meta['model']} running locally through Ollama "
               f"(prompt {meta['prompt_version']}, {str(meta['recorded_at'])[:10]}).")

history = st.session_state.setdefault("history", read_history((ROOT / "history.csv").read_text()))
totals = {"figures": 0, "check": 0, "held": 0}
record = []
for path in sorted((sample / "w2").glob("*.txt")):
    if path.name not in answers:
        continue
    text = path.read_text()
    result = review(text, answers[path.name], history, file_key=path.name)
    held = bool(result.holds)
    totals["held"] += held
    with st.container(border=True):
        status = "held" if held else f"{len(result.to_check)} of {len(result.figures)} figures need a person"
        st.markdown(f"#### {path.name}\nPayroll layout: **{result.layout}** · {status}")
        with st.expander("The W-2 as text"):
            st.text(text)
        with st.expander("What the model returned"):
            st.json(answers[path.name] if answers[path.name] is not None else "no usable answer")
        for h in result.holds:
            st.error("Held: " + h)
        for a in result.ask:
            st.warning("Message for the client: " + a)
        for n in result.notes:
            st.info(n)
        if not result.figures or held:
            record.append({"file": path.name, "held": result.holds, "ask": result.ask})
            continue
        totals["figures"] += len(result.figures)
        totals["check"] += len(result.to_check)
        rows = [{"Figure": f.name, "Model read": shown(f), "Decision": ICON[f.status],
                 "Why": f.why or "all checks passed", "Quoted from the W-2": f.quote or ""}
                for f in result.figures if f.status != "BLANK" or f.quote]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=rows_height(len(rows)),
                     column_config={"Why": st.column_config.TextColumn(width="large"),
                                    "Quoted from the W-2": st.column_config.TextColumn(width="medium")})
        edited = None
        if result.to_check:
            st.markdown("**Your check.** Fix the value if it's wrong, then tick it.")
            edited = st.data_editor(
                pd.DataFrame([{"Figure": f.name, "Model read": shown(f), "Correct value": shown(f),
                               "Checked": False} for f in result.to_check]),
                disabled=["Figure", "Model read"], hide_index=True, width="stretch",
                height=rows_height(len(result.to_check)), key=f"edit|{sample.name}|{run}|{path.name}")
        checked = {} if edited is None else {r["Figure"]: r for r in edited.to_dict("records")}
        record.append({"file": path.name, "layout": result.layout, "notes": result.notes, "ask": result.ask,
                       "figures": [{
                           "figure": f.name, "model_read": shown(f),
                           "final_value": checked[f.name]["Correct value"] if f.name in checked else shown(f),
                           "decided_by": ("person" if checked.get(f.name, {}).get("Checked") else
                                          "waiting for a person") if f.status == "CHECK" else "checks",
                           "why": f.why or "all checks passed", "quote": f.quote,
                           "track": f.track} for f in result.figures]})

st.subheader("Summary")
share = totals["check"] / totals["figures"] if totals["figures"] else 0
st.markdown(f"A person checks **{totals['check']} of {totals['figures']} figures ({share:.0%})**. "
            f"Everything else was accepted by the checks, each with its reason."
            + (f" **{totals['held']} W-2(s) held** until the client sends something new." if totals["held"] else ""))

done = [(r["layout"], f) for r in record for f in r.get("figures", []) if f["decided_by"] == "person"]
if done and st.button("Add my checks to the track record"):
    for layout, f in done:
        checked, wrong = history.get((layout, f["track"]), (0, 0))
        history[(layout, f["track"])] = (checked + 1, wrong + (str(f["final_value"]) != str(f["model_read"])))
    st.success(f"Recorded {len(done)} check(s). Layouts earn trust as checks add up.")

st.download_button("Download the reviewed W-2s (JSON)", json.dumps({
    "sample": sample.name, "reading": meta, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "settings": {k: v for k, v in CONFIG.items() if k != "model"}, "w2s": record}, indent=2, default=str),
    f"{sample.name}_reviewed.json")

report = ROOT / "EVAL_RESULTS.md"
if report.exists():
    st.subheader("Report card: 20 test W-2s with known answers")
    st.markdown(report.read_text().split("\n", 1)[1].replace("\n## ", "\n#### "))
