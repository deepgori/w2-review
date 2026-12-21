"""Make the synthetic W-2s: the four demo samples and a 20-document test set with answers.

Everything here is made up. Each layout prints the same boxes differently, the way
different payroll companies do, because that's where reading mistakes come from.
Run: python make_w2s.py
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SS, MED, EXTRA, EXTRA_OVER, BASE = 0.062, 0.0145, 0.009, 200000, 184500


def amounts(gross, k401=0.0, pretax=0.0, hsa=0.0, tips=0.0, overtime=0.0, pension=0.0,
            no_ss=False, fed=None, codes=(), box14b=None, year=2026):
    """The boxes a payroll system would print. gross includes tips and overtime pay."""
    fica = round(gross - pretax - hsa, 2)
    box1 = round(fica - k401 - pension, 2)
    box3 = box4 = box7 = None
    if not no_ss:
        box3 = round(min(fica - tips, BASE), 2)
        box7 = round(min(tips, BASE - box3), 2) if tips else None
        box4 = round(SS * (box3 + (box7 or 0)), 2)
    box6 = round(MED * fica + EXTRA * max(0, fica - EXTRA_OVER), 2)
    box12 = [("D", k401)] if k401 else []
    box12 += [("W", hsa)] if hsa else []
    box12 += [("TP", tips)] if tips else []
    box12 += [("TT", overtime)] if overtime else []
    box12 += list(codes)
    return {"tax_year": year, "boxes": {"1": box1, "2": fed if fed is not None else round(box1 * 0.11, 2),
            "3": box3, "4": box4, "5": fica, "6": box6, "7": box7},
            "box12": [[c, round(a, 2)] for c, a in box12], "box14b": box14b}


def m(x, commas=True):
    return "" if x is None else (f"{x:,.2f}" if commas else f"{x:.2f}")


# ---------- five layouts ----------

def northwind(w, b):
    t = b["boxes"]
    lines = [f"Form W-2 Wage and Tax Statement {b['tax_year']}",
             "Copy B - To Be Filed With Employee's FEDERAL Tax Return",
             f"Employer's name, address, and ZIP code: {w['employer']}",
             f"Employee's name: {w['employee']}",
             f"1 Wages, tips, other compensation  {m(t['1'])}",
             f"2 Federal income tax withheld  {m(t['2'])}",
             f"3 Social security wages  {m(t['3'])}",
             f"4 Social security tax withheld  {m(t['4'])}",
             f"5 Medicare wages and tips  {m(t['5'])}",
             f"6 Medicare tax withheld  {m(t['6'])}",
             f"7 Social security tips  {m(t['7'])}"]
    lines += [f"12{'abcd'[i]} {c}  {m(a)}" for i, (c, a) in enumerate(b["box12"])]
    if b["box14b"]:
        lines.append(f"14b Treasury tipped occupation code  {b['box14b']}")
    return "\n".join(lines + ["Prepared by Northwind Payroll"])


def summit(w, b):
    t = b["boxes"]
    pairs = [("1 Wages, tips, other comp.", "1", "2 Federal income tax withheld", "2"),
             ("3 Social security wages", "3", "4 Social security tax withheld", "4"),
             ("5 Medicare wages and tips", "5", "6 Medicare tax withheld", "6")]
    lines = [f"W-2 Wage and Tax Statement | Tax year {b['tax_year']}",
             f"Employer name: {w['employer']}", f"Employee name: {w['employee']}"]
    lines += [f"{a} {m(t[x])}      {c} {m(t[y])}" for a, x, c, y in pairs]
    lines.append(f"7 Social security tips {m(t['7'])}      8 Allocated tips")
    if b["box12"]:
        lines.append("    ".join(f"12{'abcd'[i]} {c} {m(a)}" for i, (c, a) in enumerate(b["box12"])))
    return "\n".join(lines + ["Summit Payroll Services - Employee copy"])


def tiptrack(w, b):
    t = b["boxes"]
    codes = b["box12"] + [("", None)] * (2 - len(b["box12"]))
    return "\n".join([
        f"FORM W-2  {b['tax_year']}  WAGE AND TAX STATEMENT",
        f"EMPLOYER  {w['employer']}", f"EMPLOYEE  {w['employee']}",
        "1 Wages, tips, other comp. | 2 Federal income tax withheld | 3 Social security wages",
        f"{m(t['1'])} | {m(t['2'])} | {m(t['3'])}",
        "4 Social security tax withheld | 5 Medicare wages and tips | 6 Medicare tax withheld",
        f"{m(t['4'])} | {m(t['5'])} | {m(t['6'])}",
        "7 Social security tips | 12a | 12b",
        f"{m(t['7'])} | {codes[0][0]} {m(codes[0][1])} | {codes[1][0]} {m(codes[1][1])}",
        "14b Tipped occupation code", b["box14b"] or "",
        "Printed by TipTrack Payroll"])


def county(w, b):
    t = b["boxes"]
    lines = [f"{b['tax_year']} W-2 Wage and Tax Statement", f"Employer: {w['employer']}",
             f"Employee: {w['employee']}",
             f"Box 1 - Wages, tips, other compensation: {m(t['1'])}",
             f"Box 2 - Federal income tax withheld: {m(t['2'])}",
             f"Box 3 - Social security wages: {m(t['3'])}",
             f"Box 4 - Social security tax withheld: {m(t['4'])}",
             f"Box 5 - Medicare wages and tips: {m(t['5'])}",
             f"Box 6 - Medicare tax withheld: {m(t['6'])}"]
    lines += [f"Box 12{'abcd'[i]} - Code {c}: {m(a)}" for i, (c, a) in enumerate(b["box12"])]
    if w.get("pension"):
        lines.append(f"Box 14a - Other: CalSTRS {m(w['pension'])}")
    return "\n".join(lines + ["Prepared by Harbor County Office of Education, payroll services"])


def plain(w, b):
    t = b["boxes"]
    names = ["Wages, tips, other compensation", "Federal income tax withheld", "Social security wages",
             "Social security tax withheld", "Medicare wages and tips", "Medicare tax withheld"]
    lines = [f"{b['tax_year']} Form W-2", f"Employer: {w['employer']}", f"Employee: {w['employee']}"]
    lines += [f"{n} (box {i + 1}): {m(t[str(i + 1)], commas=False)}" for i, n in enumerate(names)]
    if b["box12"]:
        lines.append("Box 12: " + "; ".join(f"{c} {m(a, commas=False)}" for c, a in b["box12"]))
    return "\n".join(lines)


LAYOUTS = {"northwind": (northwind, "Northwind Payroll"), "summit": (summit, "Summit Payroll Services"),
           "tiptrack": (tiptrack, "TipTrack Payroll"),
           "county": (county, "Harbor County Office of Education"), "plain": (plain, None)}


def write(folder, name, layout, who, boxes):
    render, printer = LAYOUTS[layout]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(render(who, boxes) + "\n")
    return {**boxes, "employer": who["employer"], "prepared_by": printer, "layout": layout}


def samples():
    s = ROOT / "samples"
    answers = {}
    alex = {"employee": "Alex Moreno"}
    answers["1_typical/w2/brightline.txt"] = write(
        s / "1_typical/w2", "brightline.txt", "northwind",
        {**alex, "employer": "Brightline Logistics Inc., 4400 Harbor Blvd, Costa Mesa CA 92626"},
        amounts(90000, k401=5790, fed=9870, codes=[("DD", 7200)]))
    answers["1_typical/w2/lumen_books.txt"] = write(
        s / "1_typical/w2", "lumen_books.txt", "summit",
        {**alex, "employer": "Lumen Books LLC, 88 Main St, Irvine CA 92614"},
        amounts(12400, hsa=1200, fed=980))
    answers["2_new_2026_codes/w2/cafe_solana.txt"] = write(
        s / "2_new_2026_codes/w2", "cafe_solana.txt", "tiptrack",
        {"employee": "Jordan Lee", "employer": "Cafe Solana Inc., 12 Ocean Ave, Laguna Beach CA 92651"},
        amounts(46800, tips=14200, overtime=1150, fed=3120))
    answers["3_teacher/w2/riverbend_usd.txt"] = write(
        s / "3_teacher/w2", "riverbend_usd.txt", "county",
        {"employee": "Taylor Brooks", "employer": "Riverbend Unified School District", "pension": 8000},
        amounts(78400, pension=8000, no_ss=True, fed=6900))
    answers["4_invalid/w2/last_year.txt"] = write(
        s / "4_invalid/w2", "last_year.txt", "northwind",
        {"employee": "Riley Chen", "employer": "Bayside Marine Supply, 210 Pier Ave, Newport Beach CA 92663"},
        amounts(52000, k401=2600, fed=4310, year=2025))
    answers["4_invalid/w2/bayside.txt"] = write(
        s / "4_invalid/w2", "bayside.txt", "northwind",
        {"employee": "Riley Chen", "employer": "Bayside Marine Supply, 210 Pier Ave, Newport Beach CA 92663"},
        amounts(54600, k401=2730, fed=4520))
    (s / "4_invalid/w2/scan_0412.txt").write_text("| ~ . ,, W - 2 ' ; :: 2 0 2 6 .\n## /// 8 4 , 2 1 0 .\n")
    answers["4_invalid/w2/scan_0412.txt"] = None
    (s / "answers.json").write_text(json.dumps(answers, indent=1))


def testset():
    rng = random.Random(2026)
    folder, answers = ROOT / "testset", {}
    people = ["Avery Kim", "Blake Ortiz", "Casey Nguyen", "Drew Patel", "Emery Shah", "Finley Cruz",
              "Gray Morales", "Harper Diaz", "Indie Park", "Jules Romero", "Kai Bennett", "Logan Reyes",
              "Morgan Ali", "Noel Castro", "Oakley Singh", "Parker Wu", "Quinn Herrera", "Reese Huang",
              "Sage Flores", "Tatum Liu"]
    companies = ["Pacific Crest Dental", "Orbital Labs Inc.", "Canyon Freight LLC", "Bluewave Studios",
                 "Mesa Verde Foods", "Ironleaf Software Inc.", "Coastline Clinics", "Redwood Grocers",
                 "Silverline Realty", "Golden Gate Tutors", "Pioneer Builders Inc.", "Harbor Light Hotel"]
    specs = (["northwind"] * 6 + ["summit"] * 6 + ["county"] * 3 + ["tiptrack"] * 3 + ["plain"] * 2)
    for i, layout in enumerate(specs):
        who = {"employee": people[i], "employer": rng.choice(companies)}
        gross = round(rng.uniform(38000, 140000), 2)
        if i in (2, 9):                                   # two high earners
            gross = round(rng.uniform(215000, 260000), 2)
        if layout == "county":
            who["employer"] = rng.choice(["Riverbend Unified School District", "Lakeview School District"])
            who["pension"] = round(gross * 0.10205, 2)
            b = amounts(gross, pension=who["pension"], no_ss=True)
        elif layout == "tiptrack":
            who["employer"] = rng.choice(["Cafe Solana Inc.", "Harbor Light Hotel", "Juniper Grill LLC"])
            tips = round(rng.uniform(6000, 22000), 2)
            b = amounts(gross, tips=tips, overtime=round(rng.uniform(400, 2500), 2),
                        box14b=["102", "000", "102"][i % 3])
        else:
            k401 = round(gross * rng.choice([0, 0.04, 0.06, 0.1]), 2)
            b = amounts(gross, k401=min(k401, 24500), pretax=rng.choice([0, 1800, 3600]),
                        hsa=rng.choice([0, 0, 1500]), codes=[("DD", rng.choice([5400, 7200, 9600]))])
        name = f"{i + 1:02d}_{layout}.txt"
        answers[name] = write(folder, name, layout, who, b)
    (folder / "answers.json").write_text(json.dumps(answers, indent=1))


if __name__ == "__main__":
    samples()
    testset()
    print("wrote samples/ and testset/")
