# Which numbers on this W-2 need a person?

An AI model reads a W-2 and its numbers flow into a tax return. When the model misreads one, the wrong number looks normal, and later checks compare the return with the same wrong number. Reviewers either check every figure, which is slow, or trust the model's confidence, which misses confident mistakes.

This prototype decides, figure by figure, which numbers a person should check:

- **The model reads** each box and quotes the text it read it from.
- **Code checks every number** four ways: the quote, the form's own math, the payroll layout's track record, and this year's rules.
- **A person checks** only what's flagged. Everything else is accepted with its reason.

The brief says no paid service is required, so the prototype uses a free open-source model, **Qwen3.5 4B**, running locally through Ollama. That also keeps the W-2s on the machine. The model is a swappable part: OpenAI, Gemini or Anthropic is one setting in `config.toml`, and any model has to pass the same report card first. The paid connections are written but weren't run, since no paid service was used. A second open-source model, Qwen3 8B, was run the same way to show a swap: it makes different mistakes, and the same checks catch them. A third, the open-weight gpt-oss-20b, ran through the same OpenAI-style connection on Groq's free tier, which is also what lets visitors to the hosted app run a real reading.

All W-2s, people and companies are made up. Not tax advice.

![The new 2026 codes sample: every mistake by the model goes to a person, with the reason](docs/tip_w2.png)

*Qwen3.5 4B read $14,200 of tips as code D (401(k) savings) and $1,150 of overtime as code T (adoption benefits), each at 0.95 confidence, though its own quotes show TP and TT. Every mistake goes to a person, with the reason.*

## Try it in 15 minutes

1. Open the live app: https://w2-review.streamlit.app. Nothing to install.
2. **Sample clients:** go through the four clients in order: **typical**, **new 2026 codes**, **teacher**, **invalid**. These replay answers recorded from real runs of the two models. Every figure shows its decision and why, and "What the model returned" shows the model's raw answer. Switch *Whose reading to check* to see Qwen3 8B's different mistakes on the same W-2, or (under **invalid**) the mistakes planted by hand.
3. **Make a new W-2:** make your own W-2 (any kind, any payroll layout, this year or last, your own amounts). The app draws it as a PDF in that payroll company's layout and pulls the text back out, and that text is what gets read, as with a W-2 downloaded from a payroll portal. You can download the PDF, or upload your own made-up W-2 PDF. Then pick who reads it: **Live AI**, a real open model (gpt-oss-20b on Groq's free tier, offered when the hosted app has a key, see below), or the **simulated reader**, which is not AI: it gives the correct reading plus the mistakes you tick, copied from what the real models did or planted. An answer key marks every figure the reading got wrong and whether the checks caught it.
   Try **Restaurant server**, tick *Box 1 given box 2's amount*, then untick the track record. The checks miss it, and the page says why.
4. **Report card:** 20 test W-2s with known answers.
5. Optional: run it locally (below), run the tests, or read `checks.py`, where every decision is made.

![The Make a new W-2 tab: a made-up restaurant W-2 drawn as a PDF, read live by gpt-oss-20b, with an answer key](docs/make_w2.png)

*Make a new W-2: a made-up restaurant W-2, drawn as a PDF and read live by gpt-oss-20b on Groq's free tier. The model took the codes from the line labels, reading "12a TP" as code A and "12b TT" as code B, much as it did on the test set. The checks sent all four wrong figures to a person and accepted every right one.*

## Run it

Needs Python 3.11 or newer (tested on 3.12). No API key or paid service.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The app replays the models' **recorded answers** from `runs/`, and the Make a new W-2 tab uses the simulated reader in `simulate.py`, so it works without a model. It draws made-up W-2s as PDFs with `fpdf2` and pulls their text with `pypdf`. Command line:

```bash
python cli.py samples/2_new_2026_codes                 # recorded Qwen3.5 4B answers
python cli.py samples/2_new_2026_codes --run qwen3_8b  # recorded Qwen3 8B answers
python cli.py samples/4_invalid --run planted          # mistakes planted by hand
python evaluate.py                                     # the report card below
pip install -r requirements-dev.txt && python -m pytest
```

### Run a model live (optional)

1. Install [Ollama](https://ollama.com) and pull a model: `ollama pull qwen3.5:4b`
2. `python run_model.py` reads every sample and test W-2 and saves the answers to `runs/<model>/`. Use `--model qwen3:8b` for another model.
3. The app then also offers the live model: on the sample clients, and in Make a new W-2, where it reads the W-2 you made (about a minute on a laptop). You can edit the W-2's text first.

### Let visitors run a real model on the hosted app (optional)

1. Make a free key at console.groq.com (no card needed).
2. In Streamlit Cloud, open the app's **Settings → Secrets** and add `GROQ_API_KEY = "..."`. Locally, put the same line in `.streamlit/secrets.toml`, which git ignores.
3. The app then offers **Live AI**: `openai/gpt-oss-20b`, an open-weight model, on Groq's free tier, moving to `openai/gpt-oss-120b` when the first is at its limit (`[hosted]` in `config.toml`). The free tier allows about 10 readings a minute and 100 a day per model, and free tiers may keep what they're sent, so use made-up W-2s only. In a firm, the `[model]` slot runs locally instead and client W-2s never leave the office. Tests never call it: they use a stand-in.

### Use a paid model instead

Change `[model]` in `config.toml`, for example `provider = "openai_compatible"` with the provider's URL, model name and the name of the environment variable holding the key. OpenAI, Gemini and other OpenAI-style APIs work this way, and `provider = "anthropic"` uses Anthropic's SDK (`pip install anthropic`). Run `python run_model.py` and `python evaluate.py` before switching: **a new model has to pass the same test W-2s first.** These connections are written but weren't run against the paid services.

## Samples and expected results

| Sample | What it shows | Expected result (recorded Qwen3.5 4B answers) |
|---|---|---|
| `1_typical` | Two W-2s from payroll layouts with a long, clean track record | **1 of 23 figures** goes to a person: box 12 on the Summit layout, which was wrong 4 of 120 times before. The rest are accepted |
| `2_new_2026_codes` | A restaurant W-2 from a layout never seen before, with the new 2026 codes for tips (TP) and overtime (TT). Box 14b is blank on the form | **12 of 14** go to a person. The model read the tips as code D (401(k) savings) and the overtime as code T (adoption benefits), and put the box label in box 14b. The checks flag both wrong codes, the TP and TT lines it never returned, the invalid box 14b and the new layout, and suggest asking the employer for a corrected W-2 |
| `3_teacher` | A California teacher's W-2: boxes 3 and 4 are blank because the job isn't covered by Social Security | **0 of 10** go to a person, plus a note for the preparer. The blanks aren't treated as errors |
| `4_invalid` | Last year's W-2, an unreadable scan, and (with `--run planted`) a W-2 read with five planted mistakes | Last year's W-2 and the scan are **held**, with a message for the client. All five planted mistakes go to a person, plus the real code D line the wrong code stood in for |

## How it decides

For each figure the model read (`checks.py`):

1. **Quote:** the quoted text must be in the W-2, name the right box and show the number. On a line that holds two boxes, the number must be the one right after its own label, and a box 12 code must sit next to its amount. A blank box whose quote shows a number is flagged. A box 12 line on the page (a code right before an amount) that the model never returned is added as a figure for a person.
2. **The form's own math:** box 4 must be 6.2% of boxes 3 + 7, up to the 2026 limit of $184,500. Box 6 must be 1.45% of box 5, plus 0.9% above $200,000. When a pair doesn't fit, both boxes go to a person. Blank boxes 3 and 4 with Medicare present are a known pattern, not an error.
3. **Track record:** a payroll layout is new until people have checked 5 of its W-2s, and a box that was wrong more than 2% of the time keeps being checked. A random 2% of accepted figures is also checked, so the record stays honest. The history in `history.csv` is made up.
4. **This year's rules:** the tax year, valid box 12 codes, and the codes new on 2026 W-2s (TP tips, TT overtime, TA). Tips without a 3-digit occupation code in box 14b mean asking the employer for a corrected W-2, unless the page shows a code the model didn't read, which goes to a person instead. A code of 000 means the tips don't count toward the tips deduction.

The model's own confidence is used too, but the report card shows how little it catches on its own.

Each figure ends up ✅ accepted, ➖ blank or 🟡 check, with its reasons. The download records what the model read, the final value, and whether the checks or a person decided.

## Report card

`python evaluate.py` grades each model's recorded answers on the 20 test W-2s against `testset/answers.json`. Full output is in [EVAL_RESULTS.md](EVAL_RESULTS.md).

| Model | How figures are chosen for a person | Misread | Caught | Sent to a person |
|---|---|---|---|---|
| Qwen3.5 4B | All checks | 19 of 224 | **19** | 81 (36%) |
| | Without the track record | | **19** | 41 (18%) |
| | The model's confidence only (below 0.80) | | **0** | 0 |
| Qwen3 8B | All checks | 33 of 225 | **33** | 96 (43%) |
| | Without the track record | | **33** | 61 (27%) |
| | The model's confidence only (below 0.80) | | **0** | 0 |
| gpt-oss-20b (Groq free tier) | All checks | 7 of 217 | **7** | 71 (33%) |
| | Without the track record | | **7** | 30 (14%) |
| | The model's confidence only (below 0.80) | | **0** | 0 |

What it shows:

- **All three models read every dollar amount in boxes 1 to 7 correctly.** Every mistake was in box 12 or box 14b: look-alike codes (DD read as D, TT read as T), codes taken from the "12a" and "12b" labels, lines left out, one box 12 amount missing a digit (gpt-oss-20b read 12,645.70 as 1,245.70 at 1.0 confidence while quoting 12,645.70), and labels or other text put in box 14b. Codes matter: TP and TT drive the new tips and overtime deductions.
- **Confidence didn't help.** Every wrong answer the models gave came with a confidence of 0.85 to 1.0, and the lines they skipped had no confidence at all, so a confidence cut-off caught none.
- **The quote, page and rule checks caught every mistake on their own.** The track record added 35 to 41 figures for a person without catching anything extra. Its job is the mistake those checks can't see, a wrong value that is quoted and fits the math, and these models didn't make one here. The Make a new W-2 tab shows one: on TipTrack's table layout, a number taken from the next column. Measuring that on real W-2s comes first. If it doesn't happen, the track record should go.
- **The math checks didn't fire on a real mistake either**, because the dollar amounts were right. They catch the planted swapped digits, and would matter more on scans.

## Changing the rules

Everything is in `config.toml`: tax year, rates and limits, tolerance, the confidence cut-off, how many checks make a layout trusted, the error rate that keeps a box under review, the spot-check rate, box 12 codes, and which codes are new this year. Next year, update the limits and clear `new_box12_codes`.

## What testing changed

- **Prompt v1 to v2:** the first prompt let the model quote bare numbers like "70,400.00". That proves the number is on the page, but not that it belongs to that box. Quotes now include the box label, and the checks require it.
- **The dropped-line check:** on the tip W-2, Qwen3.5 4B never returned the TP and TT lines. Nothing flagged a line the model left out, so the checks now compare box 12 codes printed on the page with the codes the model returned.
- **Prompt v2 to v3:** the first Qwen3 8B run wrapped every number in an object, like `{"amount": 69087.42}`, because the schema allowed any value. The checks sent every figure to a person instead of guessing. The schema now types every field, and both models were run again.
- **Making W-2s and planting mistakes on them:** ticking each mistake on made-up W-2s of every kind and layout (`tests/test_make.py`) found four gaps the 20 test W-2s hadn't shown. A look-alike code (DD read as D) passed when a D sat elsewhere on the same line. A number taken from the box next to it passed on Summit's two-box lines. A dropped box 12 line printed as "Code E: 2,400.00" went unnoticed. And junk read into box 14b drafted a message asking the client for a corrected W-2, though the form showed code 102. Each now has a check. The report card and the recorded samples didn't change, since the models didn't make these mistakes there.
- **Reading the text pulled from a PDF:** every maker test now runs twice, on the W-2's text as typed and on the text pulled back out of its PDF (153 tests). Pulling text from a PDF turns table borders and double spaces into single spaces and drops blank table cells. Every planted mistake is still caught; on TipTrack, a teacher's blank box 4 now gets the false alarm that box 3 got before.

## What is real, mocked or left out

- **Real:** the checks, review screen, track record updates, download, report card, W-2 maker and answer key, the PDF step (each made-up W-2 is drawn as a PDF and its text pulled back out with `pypdf`; an uploaded PDF goes through the same step), and the models' answers, which were recorded from real runs of Qwen3.5 4B and Qwen3 8B on a laptop (prompt w2-v3). The live model path in Make a new W-2 was run with Qwen3.5 4B: on a new tip W-2 it repeated its recorded mistakes (TP read as D, TT as T, a label in box 14b), and all five wrong figures were caught.
- **Mocked or synthetic:** every W-2 is made up. The sample clients and the 20 test W-2s are given as text, standing in for the text pulled from a PDF; the Make a new W-2 tab draws its W-2 as a PDF and reads the text pulled from it. The PDFs are drawn by the app in each payroll company's layout, not taken from real payroll systems. The review history is made up. `samples/4_invalid/planted.json` holds mistakes planted by hand, labeled as such. The simulated reader in the Make a new W-2 tab (`simulate.py`) is not AI: it returns the correct reading plus the mistakes you tick, and the app labels it as simulated.
- **Left out:** scans and phone photos (no OCR: a PDF with no text layer is held, not guessed), other forms (1099s), state boxes 15 to 20, saving the track record to a database, user accounts, and running the paid-model connections.
- **Known limits:** when a form puts labels and values on different rows, models rarely quote both rows exactly, so those figures go to a person even when the value is right. The dropped-line check only works when a box 12 code is printed right before its amount. On TipTrack's table layout a quote covers the whole row, so a number from the next column passes the quote check and only the track record catches it. A blank box in a table row gets a false alarm. The free hosted model allows about 100 readings a day per model, so a busy day can run out; the app then says so and nothing is guessed. 20 test W-2s is a small sample.

## Files

`readers.py` the model slot · `checks.py` the checks · `app.py` web page · `cli.py` command line · `run_model.py` records a model's answers · `evaluate.py` report card · `make_w2s.py` makes the synthetic W-2s · `w2_pdf.py` draws a W-2 as a PDF and pulls its text back out · `simulate.py` the simulated reader for Make a new W-2 · `config.toml` settings · `history.csv` made-up review history · `tests/`
