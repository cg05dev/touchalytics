"""Build docs/test-results-report.pdf from test-results.yaml and results/automated.json.

Same layout as the Test Case Specification (build.py). Before writing anything it checks that every
case in test-cases.yaml has a result, that every verdict is known, and that a case reported as Pass
or Partial from the automated suites has linked tests, all of which passed.

    server/.venv/bin/python docs/test-cases/build_results.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, NextPageTemplate, PageBreak, Paragraph, Spacer, Table, TableStyle

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as spec_build  # noqa: E402
from build import NAVY, RULE, Doc, grid, md, register_fonts, styles  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "docs" / "test-results-report.pdf"
VERDICTS = ["Pass", "Partial", "Fail", "Not executed", "Not applicable"]
SHADE = {"Pass": "#E2EFDA", "Partial": "#FFF2CC", "Fail": "#F8CBAD", "Not executed": "#EDEDED",
         "Not applicable": "#F2F2F2"}
W = 6.7 * inch  # text width


def load():
    spec = yaml.safe_load((HERE / "test-cases.yaml").read_text(encoding="utf-8"))
    res = yaml.safe_load((HERE / "test-results.yaml").read_text(encoding="utf-8"))
    auto = json.loads((HERE / "results" / "automated.json").read_text(encoding="utf-8"))
    return spec, res, auto


def check(spec, res, tests_by_case) -> None:
    ids = [c["id"] for c in spec["cases"]]
    results = res["results"]
    problems = [f"{i}: no result" for i in ids if i not in results]
    problems += [f"{i}: not a case in test-cases.yaml" for i in results if i not in ids]
    defects = {d["id"] for d in res["defects"]}
    for i, r in results.items():
        if r["verdict"] not in VERDICTS:
            problems.append(f"{i}: unknown verdict {r['verdict']!r}")
        if r["verdict"] in ("Partial", "Not executed") and not r.get("open"):
            problems.append(f"{i}: {r['verdict']} needs `open`")
        if r["verdict"] == "Fail" and r.get("defect") not in defects:
            problems.append(f"{i}: Fail needs a known `defect`")
        if r.get("defect") and r["defect"] not in defects:
            problems.append(f"{i}: unknown defect {r['defect']}")
        tests = tests_by_case.get(i, [])
        if r["verdict"] in ("Pass", "Partial") and "A" in r.get("source", []):
            if not tests:
                problems.append(f"{i}: cites the automated suites but no test is linked to it")
            bad = [t["name"] for t in tests if t["outcome"] != "passed"]
            if bad:
                problems.append(f"{i}: {r['verdict']} but {len(bad)} linked test(s) did not pass: {bad[:3]}")
    if problems:
        raise SystemExit("test-results.yaml is inconsistent:\n  " + "\n  ".join(problems))


def verdict_cell(v, s):
    return Paragraph(f"<b>{v}</b>", s["cell"])


def title_page(story, s, res, auto, counts, n):
    meta = res["meta"]
    commit = auto["runs"][0]["commit"]
    story += [Spacer(1, 1.6 * inch), Paragraph(meta["title"], s["title"]), Spacer(1, 14),
              Paragraph(meta["subtitle"], s["subtitle"]), Spacer(1, 10)]
    rule = Table([[""]], colWidths=[3.2 * inch], rowHeights=[2])
    rule.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 1, colors.black)]))
    story += [rule, Spacer(1, 18), Paragraph(meta["course"], s["course"]), Spacer(1, 26)]
    story += [Paragraph(a, s["center"]) for a in meta["authors"]]
    story += [Spacer(1, 24), Paragraph(f"Results for: {meta['specification']}.", s["note"]), Spacer(1, 36)]
    summary = ", ".join(f"{counts[v]} {v.lower()}" for v in VERDICTS if counts[v])
    box = [Paragraph(f'<font color="#1F4E79"><b>{meta["revision"]} · {meta["date"]}</b></font>', s["cell"]),
           Spacer(1, 4),
           Paragraph(f"Results of all {n} test cases against build <font face=\"Mono\" size=\"-1\">{commit}</font>: "
                     f"{summary}. Automated suites: "
                     + "; ".join(f"{r['suite']} {r['passed']} of {r['tests']} passed" for r in auto["runs"]) + ".",
                     s["cell"])]
    t = Table([[box]], colWidths=[5.6 * inch])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    story += [t, NextPageTemplate("body"), PageBreak()]


def summary(story, s, spec, res, auto, counts):
    story.append(Paragraph("1. Summary", s["h1"]))
    prios = [p["id"] for p in spec["priorities"]]
    by = Counter((c["priority"], res["results"][c["id"]]["verdict"]) for c in spec["cases"])
    head = [Paragraph("<b>Verdict</b>", s["cell"])] + [Paragraph(f"<b>{p}</b>", s["cell"]) for p in prios] + \
           [Paragraph("<b>All</b>", s["cell"])]
    rows = [head]
    for v in VERDICTS:
        rows.append([Paragraph(v, s["cell"])] + [Paragraph(str(by[(p, v)]), s["cell"]) for p in prios] +
                    [Paragraph(f"<b>{counts[v]}</b>", s["cell"])])
    rows.append([Paragraph("<b>Total</b>", s["cell"])] +
                [Paragraph(str(sum(by[(p, v)] for v in VERDICTS)), s["cell"]) for p in prios] +
                [Paragraph(f"<b>{sum(counts.values())}</b>", s["cell"])])
    shade = [("BACKGROUND", (0, i + 1), (0, i + 1), colors.HexColor(SHADE[v])) for i, v in enumerate(VERDICTS)]
    story += [Paragraph("1.1 Results by priority", s["h2"]),
              grid(rows, [1.6 * inch] + [0.9 * inch] * (len(prios) + 1), extra=shade)]
    pnames = "; ".join(f"{p['id']} {p['name']}" for p in spec["priorities"])
    story.append(Paragraph(f"Priorities: {md(pnames)}.", s["small"]))

    story.append(Paragraph("1.2 Automated suites", s["h2"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in ("Suite", "Command", "Tests", "Passed", "Failed", "Skipped", "Time")]]
    for r in auto["runs"]:
        rows.append([Paragraph(r["suite"], s["cell"]), Paragraph(md(f"`{r['command']}`"), s["cell"])] +
                    [Paragraph(str(r[k]), s["cell"]) for k in ("tests", "passed", "failed", "skipped")] +
                    [Paragraph(f"{r['seconds']:.0f} s" if r["seconds"] >= 1 else "under 1 s", s["cell"])])
    story.append(grid(rows, [0.7 * inch, 2.6 * inch, 0.6 * inch, 0.65 * inch, 0.6 * inch, 0.65 * inch, 0.9 * inch]))
    r0 = auto["runs"][0]
    story.append(Paragraph(md(f"Build `{r0['commit']}`, run {r0['started'][:16].replace('T', ' ')} on the evaluation "
                              "laptop (Linux, MySQL 8.4 in a throwaway container for the database tests). "
                              "Appendix A lists the tests linked to each case."), s["small"]))

    story.append(Paragraph("1.3 Findings", s["h2"]))
    for f in res["evaluation"]["findings"][:3]:
        story.append(Paragraph(f"• {md(f)}", s["left"]))
    ne = [i for i, r in res["results"].items() if r["verdict"] == "Not executed"]
    story.append(Paragraph(md(f"• {len(ne)} cases were not executed, mostly because they need the evaluation phone, "
                              "which was returned on 2026-12-03, or a script that was never built. Section 2 gives the "
                              "limits and Section 5 the open items."), s["left"]))


def method(story, s, res):
    story.append(Paragraph("2. How the Results Were Obtained", s["h1"]))
    rows = [[Paragraph("<b>Source</b>", s["cell"]), Paragraph("<b>What it is</b>", s["cell"])]]
    for src in res["sources"]:
        rows.append([Paragraph(f"<b>{src['id']}</b> {src['name']}", s["cell"]), Paragraph(md(src["text"]), s["cell"])])
    story += [Paragraph("2.1 Sources of evidence", s["h2"]), grid(rows, [1.5 * inch, W - 1.5 * inch])]
    story.append(Paragraph("2.2 Verdicts", s["h2"]))
    story.append(Paragraph(
        "<b>Pass</b>: every expected output of the case was observed. <b>Partial</b>: some were observed; the result "
        "names the rest. <b>Fail</b>: an expected output was contradicted; the result names the defect. "
        "<b>Not executed</b>: not run, with the reason. <b>Not applicable</b>: the case's own condition for this "
        "holds. A case is never reported as Pass on the strength of a partial test.", s["body"]))
    story.append(Paragraph("2.3 Limits", s["h2"]))
    for l in res["limits"]:
        story.append(Paragraph(f"• {md(l)}", s["left"]))


def results(story, s, spec, res, tests_by_case):
    story.append(Paragraph("3. Results by Test Case", s["h1"]))
    story.append(Paragraph(
        "One row per case, in the order of the Test Case Specification. Sources: A automated, I inspection, "
        "S recorded sessions, E offline evaluation. Dates are when the evidence was produced.", s["body"]))
    by_section = defaultdict(list)
    for c in spec["cases"]:
        by_section[c["id"].split("-")[1]].append(c)
    for key, sec in spec["sections"].items():
        cases = by_section.get(key, [])
        if not cases:
            continue
        rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in ("Case", "Verdict", "Evidence", "Observed, and what remains")]]
        shade = []
        for c in cases:
            r = res["results"][c["id"]]
            tests = tests_by_case.get(c["id"], [])
            ev = ", ".join(r.get("source", [])) or "—"
            if r.get("date"):
                ev += f"<br/>{r['date']}"
            if tests:
                ok = sum(t["outcome"] == "passed" for t in tests)
                ev += f"<br/>{ok}/{len(tests)} tests"
            text = md(r.get("observed", ""))
            if r.get("open"):
                text += ("<br/>" if text else "") + f"<i>Open:</i> {md(r['open'])}"
            if r.get("defect"):
                text += f" <i>Defect {r['defect']}.</i>"
            rows.append([Paragraph(f"<b>{c['id']}</b> ({c['priority']})<br/>{md(c['title'])}", s["small"]),
                         verdict_cell(r["verdict"], s), Paragraph(ev, s["small"]), Paragraph(text, s["small"])])
            shade.append(("BACKGROUND", (1, len(rows) - 1), (1, len(rows) - 1), colors.HexColor(SHADE[r["verdict"]])))
        story.append(Paragraph(f"3.{list(spec['sections']).index(key) + 1} {sec['title']} "
                               f"(Requirements §{sec['req']})", s["h2"]))
        story.append(grid(rows, [1.75 * inch, 0.75 * inch, 0.75 * inch, W - 3.25 * inch], extra=shade))


def evaluation(story, s, res):
    ev = res["evaluation"]
    story.append(Paragraph("4. Evaluation on Real Users", s["h1"]))
    story.append(Paragraph(md(ev["intro"]), s["body"]))
    for n, t in enumerate(ev["tables"], 1):
        total = sum(t["widths"])
        widths = [w / total * W for w in t["widths"]]
        rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in t["columns"]]]
        rows += [[Paragraph(md(v), s["small"]) for v in row] for row in t["rows"]]
        story.append(KeepTogether([Paragraph(f"4.{n} {t['title']}", s["h2"]), grid(rows, widths),
                                   Paragraph(md(t["note"]), s["small"])]))
    story.append(Paragraph(f"4.{len(ev['tables']) + 1} Findings", s["h2"]))
    for f in ev["findings"]:
        story.append(Paragraph(f"• {md(f)}", s["left"]))


def defects(story, s, spec, res):
    story.append(Paragraph("5. Defects and Open Items", s["h1"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in ("ID", "Defect", "Found", "Severity", "Status")]]
    for d in res["defects"]:
        rows.append([Paragraph(f"<b>{d['id']}</b>", s["cell"]),
                     Paragraph(f"<b>{md(d['title'])}</b>. {md(d['text'])}", s["small"]),
                     Paragraph(md(d["found"]), s["small"]), Paragraph(md(d["severity"]), s["small"]),
                     Paragraph(md(d["status"]), s["small"])])
    story += [Paragraph("5.1 Defects", s["h2"]),
              grid(rows, [0.45 * inch, 2.35 * inch, 1.15 * inch, 0.85 * inch, W - 4.8 * inch])]
    titles = {c["id"]: c for c in spec["cases"]}
    rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in ("Case", "Why it was not executed")]]
    for i, r in res["results"].items():
        if r["verdict"] == "Not executed":
            rows.append([Paragraph(f"<b>{i}</b> ({titles[i]['priority']})<br/>{md(titles[i]['title'])}", s["small"]),
                         Paragraph(md(r["open"]), s["small"])])
    story += [Paragraph("5.2 Cases not executed", s["h2"]), grid(rows, [2.4 * inch, W - 2.4 * inch])]


def appendix(story, s, spec, auto, tests_by_case):
    story += [PageBreak(), Paragraph("Appendix A. Automated Tests by Case", s["h1"])]
    story.append(Paragraph(md(
        "Each test is linked to the cases it verifies by the case IDs in its name, comments or section header, or "
        "by the explicit list in `docs/test-cases/collect_results.py`. A test can verify more than one case. "
        "The full list with timings is `docs/test-cases/results/automated.json`."), s["body"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in ("Case", "Passed", "Tests (file: count)")]]
    for c in spec["cases"]:
        tests = tests_by_case.get(c["id"], [])
        if not tests:
            continue
        files = Counter(Path(t["file"]).name for t in tests)
        ok = sum(t["outcome"] == "passed" for t in tests)
        rows.append([Paragraph(f"<b>{c['id']}</b>", s["small"]), Paragraph(f"{ok} of {len(tests)}", s["small"]),
                     Paragraph(md(", ".join(f"`{f}`: {n}" for f, n in sorted(files.items()))), s["small"])])
    story.append(grid(rows, [0.9 * inch, 0.8 * inch, W - 1.7 * inch]))
    unlinked = Counter(Path(t["file"]).name for t in auto["tests"] if not t["cases"])
    if unlinked:
        failed = sum(t["outcome"] != "passed" for t in auto["tests"] if not t["cases"])
        story.append(Paragraph(md(
            f"Supporting tests linked to no case ({sum(unlinked.values())}, {failed} not passed): "
            + ", ".join(f"`{f}` {n}" for f, n in sorted(unlinked.items()))
            + ". They check the specification documents themselves, the feature reference, and other "
              "details below the level of a case."), s["small"]))


def build(out: Path = OUT) -> Path:
    spec, res, auto = load()
    tests_by_case = defaultdict(list)
    for t in auto["tests"]:
        for c in t["cases"]:
            tests_by_case[c].append(t)
    check(spec, res, tests_by_case)
    register_fonts()
    s = styles()
    counts = Counter(res["results"][c["id"]]["verdict"] for c in spec["cases"])
    doc = Doc(out, f"{res['meta']['title']}   |   {res['meta']['subtitle']}")
    doc.title = "Touchalytics Phase 2 — Test Results Report"
    story = []
    title_page(story, s, res, auto, counts, len(spec["cases"]))
    spec_build.contents(story, s)
    summary(story, s, spec, res, auto, counts)
    method(story, s, res)
    results(story, s, spec, res, tests_by_case)
    evaluation(story, s, res)
    defects(story, s, spec, res)
    appendix(story, s, spec, auto, tests_by_case)
    doc.multiBuild(story)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT))
