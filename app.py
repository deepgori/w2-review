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
from w2_pdf import text_of, to_pdf, to_png

ROOT = Path(__file__).resolve().parent
SAMPLES = sorted(p for p in (ROOT / "samples").iterdir() if p.is_dir())
ABOUT = {
    "1_typical": "Alex has two jobs. Both W-2s come from payroll layouts the firm has checked hundreds of times.",
    "2_new_2026_codes": "A restaurant server's W-2 from a payroll layout never seen before, with the new 2026 "
                        "codes for tips and overtime. Box 14b, the tipped occupation code, is blank on the form.",
    "3_teacher": "A California teacher. Boxes 3 and 4 are blank because the job isn't covered by Social "
                 "Security, so the usual math doesn't apply.",
    "4_invalid": "Last year's W-2, an unreadable scan, and a W-2 read with mistakes planted by hand."}
HOSTED = CONFIG.get("hosted", {})
RUN_NAMES = {"qwen3.5_4b": "Qwen3.5 4B (recorded)", "qwen3_8b": "Qwen3 8B (recorded)",
             "openai_gpt_oss_20b": "gpt-oss-20b (recorded)",
             "planted": "Planted mistakes (by hand)",
             "hosted": f"Live AI: {HOSTED.get('names', ['?'])[0].split('/')[-1]} ({HOSTED.get('label', 'hosted')})",
             "live": f"Live model: {CONFIG['model']['name']} (local)"}
ICON = {"ACCEPT": "✅ accepted", "BLANK": "➖ blank", "CHECK": "🟡 check"}
COLUMNS = {"Answer key": st.column_config.TextColumn(width=125),    # room for "✘ wrong, MISSED"
           "Why": st.column_config.TextColumn(width="large"),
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


def secret(name):
    """A key from the environment or Streamlit secrets, or None. Keys are never shown on the page."""
    if not name:
        return None
    if os.getenv(name):
        return os.getenv(name)
    try:
        return st.secrets.get(name)
    except Exception:                                   # no secrets file
        return None


def hosted_ready():
    return bool(HOSTED and secret(HOSTED.get("api_key_env")))


def read_live(text, reader):
    """A live reading and the model that made it. The hosted slot tries its free models in order,
    moving on when one is at its free limit or no longer offered."""
    if reader == "live":
        return read_w2(text)["parsed"], CONFIG["model"]["name"]
    import openai
    for i, name in enumerate(HOSTED["names"]):
        cfg = {**HOSTED, "name": name, "api_key": secret(HOSTED["api_key_env"])}
        try:
            return read_w2(text, cfg)["parsed"], name
        except (openai.RateLimitError, openai.NotFoundError):
            if i == len(HOSTED["names"]) - 1:
                raise


def failure(e):
    if type(e).__name__ == "RateLimitError":
        return ("The free hosted model is at its limit (free tiers allow a set number of readings a minute and "
                "a day). Try again in a minute, or use the simulated reader. Nothing was guessed.")
    return f"The model call failed ({type(e).__name__}). Nothing was guessed."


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
    runs += ["hosted"] if hosted_ready() else []
    runs += ["live"] if live_model_ready() else []
    run = st.radio("Whose reading to check", runs, format_func=lambda r: RUN_NAMES.get(r, r), horizontal=True)
    if run is None:
        st.error("No recorded model answers found. Run: python run_model.py")
        return

    if run in ("hosted", "live"):
        cache = st.session_state.setdefault("live", {})
        answers, models = {}, set()
        for path in sorted((sample / "w2").glob("*.txt")):
            key = (str(path), run)
            if key not in cache:
                with st.spinner(f"{RUN_NAMES[run]} is reading {path.name}..."):
                    try:
                        cache[key] = read_live(path.read_text(), run)
                    except Exception as e:
                        st.error(failure(e))
                        return
            answers[path.name], model = cache[key]
            models.add(model)
        meta = {"model": ", ".join(sorted(models)), "prompt_version": PROMPT_VERSION, "recorded_at": "live"}
        st.caption(f"Read live just now by {meta['model']}" + (
            f" on {HOSTED['label']}. The W-2 text goes to the hosted model, which is fine for made-up W-2s; "
            "in a firm the same code runs a local model." if run == "hosted" else ", running on this computer."))
    elif run == "planted":
        answers = load_answers(sample, run)
        meta = {"model": "none: planted by hand", "prompt_version": None, "recorded_at": None}
        st.caption(json.loads((sample / "planted.json").read_text())["note"])
    else:
        answers = load_answers(sample, run)
        saved = next((ROOT / "runs" / run / "samples" / sample.name).rglob("*.json"))
        meta = {k: json.loads(saved.read_text()).get(k) for k in ("model", "prompt_version", "recorded_at", "provider")}
        where = "running locally through Ollama" if meta["provider"] == "ollama" else f"on {HOSTED['label']}"
        st.caption(f"Recorded answers from {meta['model']} {where} "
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


@st.cache_data(show_spinner=False, max_entries=64)
def as_pdf(text):
    """A made-up W-2 drawn as a PDF, its picture, and the text pulled back out of it."""
    pdf = to_pdf(text)
    return pdf, to_png(pdf), text_of(pdf)


@st.cache_data(show_spinner=False, max_entries=8)
def read_upload(data):
    """An uploaded PDF's picture and text. A scan or photo gives a picture but almost no text."""
    return to_png(data), text_of(data)


def show_maker(history):
    st.markdown("Make a made-up W-2 as a PDF, have it read, and see which numbers the checks send to a "
                "person. The checks are the same code as in the other tabs.")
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
    with st.expander("Or upload your own W-2 PDF (made-up numbers only)"):
        upload = st.file_uploader("A W-2 PDF", type="pdf", max_upload_size=5, key="make_upload",
                                  label_visibility="collapsed")
        st.caption("The app pulls the text out of the PDF and a live model reads it. There's no answer key for "
                   "an upload. A scan or phone photo has no text to pull, so it's held rather than guessed.")
    if upload is not None:
        try:
            picture, made = read_upload(upload.getvalue())
        except Exception:
            st.error("That file couldn't be opened as a PDF.")
            return
        pdf, truth, source = None, None, upload.name
    else:
        try:
            made, truth = make_one(kind, layout, n, year, seed)
        except ValueError as e:
            st.error(str(e))
            return
        pdf, picture, made = as_pdf(made)
        source = "made up"

    readers = (["hosted"] if hosted_ready() else []) + (["simulated"] if truth else []) + \
        (["live"] if live_model_ready() else [])
    if truth is None and len(made.split()) < CONFIG["min_readable_words"]:
        st.image(picture, width=480)
        st.warning("Held: this PDF has almost no text to pull, so it's likely a scan or a photo. Reading scans "
                   "needs OCR, which this prototype doesn't do, so nothing was read or guessed.")
        return
    if not readers:
        st.info("Reading an uploaded W-2 needs a live model, and none is set up here.")
        return
    paper, controls = st.columns([1.3, 1])
    with controls:
        names = {**RUN_NAMES, "simulated": "Simulated reader (no AI)"}
        reader = st.radio("Who reads it", readers, horizontal=True, key="make_reader",
                          format_func=lambda r: names.get(r, r))
        picked = []
        if reader == "hosted":
            st.caption(f"A real open model reads the W-2 text on {HOSTED['label']}, so use made-up W-2s only. "
                       "In a firm, the same code runs a local model and client W-2s never leave the office.")
        if reader == "simulated":
            st.caption(("No model runs in this mode" if hosted_ready() else "No model runs on this hosted page")
                       + ", so the reading here is simulated: the correct reading with real quotes, plus the "
                       "mistakes you tick.")
            st.markdown("**Mistakes the reader makes**")
            picked = [k for k, m in MISTAKES.items()
                      if st.checkbox(f"{m.label} · *{m.source}*", value=k == "lookalike", key=f"make_mistake|{k}")]
            st.caption("A model name means that model made this mistake on the test W-2s. Planted ones test "
                       "checks the models never triggered, since both read every dollar amount right. Like "
                       "the real models, the simulated reader is 0.95 sure of every answer.")
        use_track = st.checkbox("Use the payroll layout's track record", value=True, key="make_track")
    with paper:
        st.markdown(f"**The W-2** ({source})")
        st.image(picture, width="stretch")
        if pdf:
            st.download_button("Download this W-2 as a PDF", pdf, f"w2_{kind}_{layout}_{year}_{seed}.pdf",
                               "application/pdf", key="make_pdf")
        label = "The text pulled from the PDF: what the reader reads"
        if reader in ("hosted", "live"):
            text = st.text_area(label + ". You can edit it.", made, height=300,
                                key="make_text|" + hashlib.sha256(made.encode()).hexdigest()[:12])
        else:
            text = made
            with st.expander(label):
                st.code(made, language=None, wrap_lines=True)

    if reader == "simulated":
        reading, done = simulated_reading(text, truth, picked)
        with controls:
            if done:
                st.markdown("**What the reader did**\n" + "\n".join(
                    f"- {did}" if did else f"- {MISTAKES[k].label}: nothing on this W-2 left for it to change"
                    for k, did in done))
    else:
        cache = st.session_state.setdefault("live_made", {})
        if (text, reader) not in cache:
            slot = controls.empty()                     # the button goes away once the reading is in
            with slot.container():
                go = st.button("Read it with AI", type="primary", key="make_read")
                st.caption("Takes a few seconds." if reader == "hosted" else "Takes about a minute on a laptop.")
            if not go:
                return
            with st.spinner(f"{names[reader]} is reading the W-2..."):
                try:
                    cache[(text, reader)] = read_live(text, reader)
                except Exception as e:
                    st.error(failure(e))
                    return
            slot.empty()
        (reading, model), done = cache[(text, reader)], []
        with controls, st.expander(f"What {model} returned"):
            st.json(reading if reading is not None else "no usable answer")

    file_key = f"made|{kind}|{layout}|{seed}" if truth else "upload|" + hashlib.sha256(made.encode()).hexdigest()[:12]
    result = review(text, reading, history, file_key=file_key, use_history=use_track)
    graded = truth is not None and text == made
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
        st.markdown(("There's no answer key for an uploaded W-2. " if truth is None else
                     "You edited the W-2, so there's no answer key. ")
                    + f"{len(result.to_check)} of {len(result.figures)} figures go to a person.")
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
    st.markdown("How the checks did on 20 test W-2s with known answers, read by three real open-weight models: two on a laptop, one on Groq's free tier.")
    st.markdown(report.read_text().split("\n", 1)[1].replace("\n## ", "\n#### "))


st.set_page_config(page_title="W-2 review", layout="wide")
st.title("Which numbers on this W-2 need a person?")
st.caption("An AI model reads each W-2 and quotes what it read. Code checks every number against the "
           "quote, the form's own math, the payroll layout's track record and this year's rules. A person "
           "checks only what's flagged. All W-2s are made up. Not tax advice.")
with st.expander("New here? How to read this page", expanded=True):
    st.markdown(
        "- **Sample clients:** answers recorded from three real open-weight models. Every number gets a "
        "decision: ✅ **accepted**, with the checks it passed, or 🟡 **check**, with the reason a person "
        "should look. Suggested order: **typical**, **new 2026 codes** (real mistakes by the model, each "
        "caught), **teacher** (unusual but valid, so no false alarm), **invalid** (last year's W-2, an "
        "unreadable scan, and mistakes planted by hand). Switch *Whose reading to check* to compare models"
        + (", or pick **Live AI** to have a real open model read them now.\n" if hosted_ready() else ".\n")
        + ("- **Make a new W-2:** make your own W-2, drawn as a PDF, and have a real open model read the text "
           "pulled from it, or tick mistakes for a simulated reader to make. Either way, see which figures the checks send to a person and "
           "whether the answer key agrees.\n" if hosted_ready() else
           "- **Make a new W-2:** make your own W-2, drawn as a PDF, tick mistakes for the reader to make, and see "
           "which checks catch them. No model runs on this hosted page, so that reading is simulated and "
           "labeled as such.\n")
        + "- **Report card:** how the checks did on 20 test W-2s with known answers.")

history = st.session_state.setdefault("history", read_history((ROOT / "history.csv").read_text()))
samples_tab, make_tab, report_tab = st.tabs(["Sample clients", "Make a new W-2", "Report card"])
with samples_tab:
    show_samples(history)
with make_tab:
    show_maker(history)
with report_tab:
    show_report()
