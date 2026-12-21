"""Which numbers on this W-2 need a person? Run: streamlit run app.py"""
import hashlib
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from checks import CONFIG, read_history, review
from cli import load_answers
from make_w2s import KINDS, LAYOUTS, USUAL_LAYOUT, make_one, numbers
from readers import PROMPT_VERSION, read_w2
from simulate import MISTAKES, answer_key, simulated_reading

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
COLUMNS = {"Why": st.column_config.TextColumn(width="large"),
           "Quoted from the W-2": st.column_config.TextColumn(width="medium")}
LAYOUT_ORDER = ["northwind", "summit", "tiptrack", "county", "plain"]
CHECK_NAMES = {"quote": "the quote check", "math": "the math check", "rules": "this year's rules",
               "track": "the track record", "spot": "a spot check", "confidence": "low confidence"}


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


def show_messages(result):
    for h in result.holds:
        st.error("Held: " + h)
    for a in result.ask:
        st.warning("Message for the client: " + a)
    for n in result.notes:
        st.info(n)


# ---------- tab 1: sample clients, read by real models ----------

def show_samples(history):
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
        return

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
                        return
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
            show_messages(result)
            if not result.figures or held:
                record.append({"file": path.name, "held": result.holds, "ask": result.ask})
                continue
            totals["figures"] += len(result.figures)
            totals["check"] += len(result.to_check)
            rows = [{"Figure": f.name, "Model read": shown(f), "Decision": ICON[f.status],
                     "Why": f.why or "all checks passed", "Quoted from the W-2": f.quote or ""}
                    for f in result.figures if f.status != "BLANK" or f.quote]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=rows_height(len(rows)),
                         column_config=COLUMNS)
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
                + (f" **{totals['held']} W-2(s) held** until the client sends something new." if totals["held"]
                   else ""))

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


# ---------- tab 2: make a new W-2 and pick the reader's mistakes ----------

def layout_label(layout, history):
    if layout not in LAYOUTS:
        return layout
    printer = LAYOUTS[layout][1]
    if printer is None:
        return "No payroll company printed (no track record)"
    checked, _ = history.get((printer, "box1"), (0, 0))
    if checked < CONFIG["min_reviews"]:
        return f"{printer} (new: {checked} W-2s checked)"
    box12_checked, box12_wrong = history.get((printer, "box12"), (0, 0))
    shaky = box12_checked and box12_wrong / box12_checked > CONFIG["max_error_rate"]
    return f"{printer} ({checked} checked" + (f", box 12 wrong {box12_wrong} times)" if shaky else ")")


def change_numbers(n, kind, seed):
    """Inputs prefilled with the made-up amounts. New numbers start them fresh."""
    fields = [("gross", "Gross pay, including tips and overtime"),
              ("retirement", "403(b) savings, code E" if kind == "teacher" else "401(k) savings, code D"),
              ("health", "Health coverage, code DD"), ("hsa", "HSA, code W"),
              ("tips", "Tips: box 7 and code TP"), ("overtime", "Qualified overtime, code TT"),
              ("pension", "Pension, box 14a")]
    cols = st.columns(3)
    for i, (k, label) in enumerate(fields):
        n[k] = cols[i % 3].number_input(label, min_value=0.0, max_value=2_000_000.0, value=float(n[k]),
                                         step=100.0, format="%.2f", key=f"make|{kind}|{seed}|{k}")
    codes = {"102": "102: a tipped occupation", "000": "000: not a tipped occupation", "": "blank on the form"}
    n["box14b"] = cols[1].selectbox("Box 14b occupation code", list(codes), index=list(codes).index(n["box14b"] or ""),
                                    format_func=lambda c: codes.get(c, c), key=f"make|{kind}|{seed}|box14b") or None
    n["social_security"] = cols[2].checkbox("Covered by Social Security", value=n["social_security"],
                                            key=f"make|{kind}|{seed}|ss")
    return n


def show_maker(history):
    st.markdown("Make a made-up W-2, pick mistakes for the reader to make, and see which ones the checks "
                "catch. The checks are the same code as in the other tabs.")
    c1, c2, c3, c4 = st.columns([3, 3, 1.2, 1.4], vertical_alignment="bottom")
    kind = c1.selectbox("Kind of W-2", list(KINDS), format_func=lambda k: KINDS.get(k, k), key="make_kind")
    layout = c2.selectbox("Printed by", LAYOUT_ORDER, index=LAYOUT_ORDER.index(USUAL_LAYOUT[kind]),
                          format_func=lambda name: layout_label(name, history), key=f"make_layout|{kind}")
    year = c3.selectbox("Tax year", [CONFIG["tax_year"], CONFIG["tax_year"] - 1], key="make_year")
    seed = st.session_state.setdefault("make_seed", 1)
    if c4.button("🎲 New numbers", help="Same kind of W-2, new made-up amounts and names"):
        seed = st.session_state["make_seed"] = seed + 1
    with st.expander("Change the numbers"):
        n = change_numbers(numbers(kind, seed), kind, seed)
    try:
        made, truth = make_one(kind, layout, n, year, seed)
    except ValueError as e:
        st.error(str(e))
        return

    readers = ["simulated"] + (["live"] if live_model_ready() else [])
    paper, controls = st.columns([1.3, 1])
    with controls:
        names = {"simulated": "Simulated reader (no AI)", "live": f"Live model: {CONFIG['model']['name']}"}
        reader = st.radio("Who reads it", readers, horizontal=True, key="make_reader",
                          format_func=lambda r: names.get(r, r))
        picked = []
        if reader == "simulated":
            st.caption("No model runs on this hosted page, so the reading here is simulated: the correct "
                       "reading with real quotes, plus the mistakes you tick.")
            st.markdown("**Mistakes the reader makes**")
            picked = [k for k, m in MISTAKES.items()
                      if st.checkbox(f"{m.label} · *{m.source}*", value=k == "lookalike", key=f"make_mistake|{k}")]
            st.caption("A model name means that model made this mistake on the test W-2s. Planted ones test "
                       "checks the models never triggered, since both read every dollar amount right. Like "
                       "the real models, the simulated reader is 0.95 sure of every answer.")
        use_track = st.checkbox("Use the payroll layout's track record", value=True, key="make_track")
    with paper:
        st.markdown("**The W-2** (made up)")
        if reader == "live":
            text = st.text_area("The W-2 as text. You can edit it.", made, height=420,
                                key="make_text|" + hashlib.sha256(made.encode()).hexdigest()[:12])
        else:
            text = made
            st.code(made, language=None, wrap_lines=True)

    if reader == "simulated":
        reading, done = simulated_reading(text, truth, picked)
        with controls:
            if done:
                st.markdown("**What the reader did**\n" + "\n".join(
                    f"- {did}" if did else f"- {MISTAKES[k].label}: nothing on this W-2 left for it to change"
                    for k, did in done))
    else:
        model = CONFIG["model"]["name"]
        cache = st.session_state.setdefault("live_made", {})
        if (text, model) not in cache:
            with controls:
                go = st.button(f"Read it with {model}", type="primary")
                st.caption("Takes about a minute on a laptop.")
            if not go:
                return
            with st.spinner(f"{model} is reading the W-2..."):
                try:
                    cache[(text, model)] = read_w2(text)["parsed"]
                except Exception as e:
                    st.error(f"The model call failed ({type(e).__name__}). Nothing was guessed.")
                    return
        reading, done = cache[(text, model)], []
        with controls, st.expander("What the model returned"):
            st.json(reading if reading is not None else "no usable answer")

    result = review(text, reading, history, file_key=f"made|{kind}|{layout}|{seed}", use_history=use_track)
    graded = text == made
    st.markdown(f"#### What the checks decided\nPayroll layout: **{result.layout}**")
    show_messages(result)
    if not result.figures:
        return
    key, left = answer_key(result.figures, truth) if graded else ([("", None)] * len(result.figures), [])
    rows = []
    for f, (right, wrong) in zip(result.figures, key):
        if f.status == "BLANK" and not f.quote and not wrong:
            continue
        row = {"Figure": f.name, "Read": shown(f)}
        if graded:
            row["Right answer"] = right
        row["Decision"] = ICON[f.status]
        if graded:
            row["Answer key"] = ("not graded" if wrong is None else "✔ right" if not wrong else
                                 "✘ wrong, caught" if f.status == "CHECK" else "✘ wrong, MISSED")
        row["Why"] = f.why or "all checks passed"
        row["Quoted from the W-2"] = f.quote or ""
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=rows_height(len(rows)),
                 column_config=COLUMNS)

    if not graded:
        st.markdown(f"You edited the W-2, so there's no answer key. {len(result.to_check)} of "
                    f"{len(result.figures)} figures go to a person.")
        return
    wrong = [(f, right) for f, (right, w) in zip(result.figures, key) if w]
    caught = [f for f, _ in wrong if f.status == "CHECK"]
    extra = [f for f, (_, w) in zip(result.figures, key) if w is False and f.status == "CHECK"]
    flagged_by = Counter(CHECK_NAMES[k] for f in extra for k in {k for k, _ in f.reasons})
    summary = (f"**{len(wrong)} wrong figure{'s' if len(wrong) != 1 else ''} in this reading. The checks sent "
               f"{len(caught)} of {len(wrong)} to a person.**" if wrong else "**This reading is right everywhere.**")
    if extra:
        flags = [f"{name} ({count})" for name, count in flagged_by.most_common()]
        summary += (f" {len(extra)} right figure{'s' if len(extra) != 1 else ''} went to a person too, flagged by "
                    + (", ".join(flags[:-1]) + " and " + flags[-1] if len(flags) > 1 else flags[0]) + ".")
    else:
        summary += " No right figure was sent to a person."
    st.markdown(summary)
    missed = [f"{f.name} (read {shown(f) or 'blank'}, right answer {right})" for f, right in wrong
              if f.status != "CHECK"]
    missed += [f"box 12 line {code} {amount:,.2f}, which the reader never returned" for code, amount in left]
    if missed:
        st.error("Missed: " + "; ".join(missed) + ". "
                 + " ".join(MISTAKES[k].can_slip for k in picked if MISTAKES[k].can_slip))


# ---------- tab 3: report card ----------

def show_report():
    report = ROOT / "EVAL_RESULTS.md"
    if not report.exists():
        st.info("No report card yet. Run: python evaluate.py")
        return
    st.markdown("How the checks did on 20 test W-2s with known answers, read by two real open-source models.")
    st.markdown(report.read_text().split("\n", 1)[1].replace("\n## ", "\n#### "))


st.set_page_config(page_title="W-2 review", layout="wide")
st.title("Which numbers on this W-2 need a person?")
st.caption("An AI model reads each W-2 and quotes what it read. Code checks every number against the "
           "quote, the form's own math, the payroll layout's track record and this year's rules. A person "
           "checks only what's flagged. All W-2s are made up. Not tax advice.")
with st.expander("New here? How to read this page", expanded=True):
    st.markdown(
        "- **Sample clients:** answers recorded from two real open-source models. Every number gets a "
        "decision: ✅ **accepted**, with the checks it passed, or 🟡 **check**, with the reason a person "
        "should look. Suggested order: **typical**, **new 2026 codes** (real mistakes by the model, each "
        "caught), **teacher** (unusual but valid, so no false alarm), **invalid** (last year's W-2, an "
        "unreadable scan, and mistakes planted by hand). Switch *Whose reading to check* to compare models.\n"
        "- **Make a new W-2:** make your own W-2, tick mistakes for the reader to make, and see which checks "
        "catch them. No model runs on this hosted page, so that reading is simulated and labeled as such.\n"
        "- **Report card:** how the checks did on 20 test W-2s with known answers.")

history = st.session_state.setdefault("history", read_history((ROOT / "history.csv").read_text()))
samples_tab, make_tab, report_tab = st.tabs(["Sample clients", "Make a new W-2", "Report card"])
with samples_tab:
    show_samples(history)
with make_tab:
    show_maker(history)
with report_tab:
    show_report()
