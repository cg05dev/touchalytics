"""Build docs/test-case-specification.pdf from requirements.yaml and test-cases.yaml.

    server/.venv/bin/python docs/test-cases/build.py [output.pdf]

The layout follows the Requirements Book and the SDD: Liberation Serif, navy headings, a running
header with a rule, centred page numbers, and tables with a grey header row. Everything that can
be derived (traceability matrix, coverage summary, critical-path order) is computed from the YAML,
so editing the YAML and rebuilding keeps the document consistent.
"""
from __future__ import annotations

import html
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_OUT = ROOT / "docs" / "test-case-specification.pdf"
FONT_DIR = Path("/usr/share/fonts/truetype")

NAVY = colors.HexColor("#1F4E79")
GREY = colors.HexColor("#D9D9D9")
LIGHT = colors.HexColor("#F2F2F2")
RULE = colors.HexColor("#808080")
P1_FILL = colors.HexColor("#FBE5D6")

TIGHT = [("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8)]
CASE_REF = re.compile(r"TC-[A-Z]+-\d{2}")


def load():
    reqs = yaml.safe_load((HERE / "requirements.yaml").read_text(encoding="utf-8"))
    spec = yaml.safe_load((HERE / "test-cases.yaml").read_text(encoding="utf-8"))
    return reqs, spec


# ------------------------------------------------------------------ fonts and styles
def register_fonts():
    faces = {
        "Serif": "LiberationSerif-Regular.ttf", "Serif-Bold": "LiberationSerif-Bold.ttf",
        "Serif-Italic": "LiberationSerif-Italic.ttf", "Serif-BoldItalic": "LiberationSerif-BoldItalic.ttf",
        "Mono": "LiberationMono-Regular.ttf", "Mono-Bold": "LiberationMono-Bold.ttf",
    }
    for name, file in faces.items():
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic",
                                  boldItalic="Serif-BoldItalic")
    pdfmetrics.registerFontFamily("Mono", normal="Mono", bold="Mono-Bold", italic="Mono", boldItalic="Mono-Bold")


def styles():
    base = ParagraphStyle("body", fontName="Serif", fontSize=10.5, leading=13, alignment=TA_JUSTIFY,
                          spaceAfter=4, bulletFontName="Serif")
    s = {
        "body": base,
        "left": ParagraphStyle("left", parent=base, alignment=0),
        "cell": ParagraphStyle("cell", parent=base, fontSize=9, leading=11, alignment=0, spaceAfter=0),
        "cellb": ParagraphStyle("cellb", parent=base, fontName="Serif-Bold", fontSize=9.5, leading=11.5,
                                alignment=0, spaceAfter=0),
        "small": ParagraphStyle("small", parent=base, fontSize=8, leading=9.5, alignment=0, spaceAfter=0),
        "tiny": ParagraphStyle("tiny", parent=base, fontSize=8, leading=9.5, alignment=0, spaceAfter=0,
                               textColor=colors.HexColor("#333333")),
        "smallb": ParagraphStyle("smallb", parent=base, fontName="Serif-Bold", fontSize=8.5, leading=10.5,
                                 alignment=0, spaceAfter=0),
        "h1": ParagraphStyle("h1", fontName="Serif-Bold", fontSize=15, leading=19, textColor=NAVY,
                             spaceBefore=6, spaceAfter=8, keepWithNext=1),
        "h2": ParagraphStyle("h2", fontName="Serif-Bold", fontSize=12, leading=15, textColor=NAVY,
                             spaceBefore=8, spaceAfter=4, keepWithNext=1),
        "title": ParagraphStyle("title", fontName="Serif-Bold", fontSize=30, leading=36, textColor=NAVY,
                                alignment=TA_CENTER),
        "subtitle": ParagraphStyle("subtitle", fontName="Serif", fontSize=15, leading=19, alignment=TA_CENTER),
        "center": ParagraphStyle("center", fontName="Serif", fontSize=11, leading=15, alignment=TA_CENTER),
        "course": ParagraphStyle("course", fontName="Serif-Italic", fontSize=11, leading=15, textColor=NAVY,
                                 alignment=TA_CENTER),
        "note": ParagraphStyle("note", fontName="Serif-Italic", fontSize=9.5, leading=13, alignment=TA_CENTER,
                               textColor=colors.HexColor("#444444")),
        "toc1": ParagraphStyle("toc1", fontName="Serif-Bold", fontSize=11, leading=16, leftIndent=0),
        "toc2": ParagraphStyle("toc2", fontName="Serif", fontSize=10.5, leading=14, leftIndent=18),
    }
    return s


def md(text: str) -> str:
    """The YAML's inline markup (`code`, **bold**, <super>) to reportlab paragraph markup."""
    out = html.escape(str(text), quote=False)
    out = out.replace("&lt;super&gt;", "<super>").replace("&lt;/super&gt;", "</super>")
    out = re.sub(r"`([^`]+)`", r'<font face="Mono" size="-1">\1</font>', out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    return out


# ------------------------------------------------------------------ document template
class Doc(BaseDocTemplate):
    def __init__(self, path, header):
        super().__init__(str(path), pagesize=letter, leftMargin=0.9 * inch, rightMargin=0.9 * inch,
                         topMargin=0.85 * inch, bottomMargin=0.75 * inch,
                         title="Touchalytics Phase 2 — Test Case Specification",
                         author="Christian Garrelts, Marqus McIntosh, Brendan Kelley",
                         subject="EE418 Software Eng Senior Design", initialFontName="Serif")
        self.header = header
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="f", leftPadding=0,
                      rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([
            PageTemplate("title", [frame], onPage=self.footer),
            PageTemplate("body", [frame], onPage=self.header_footer),
        ])

    def footer(self, canvas, doc):
        canvas.saveState()
        canvas.setFont("Serif", 9)
        canvas.drawCentredString(letter[0] / 2, 0.5 * inch, str(doc.page))
        canvas.restoreState()

    def header_footer(self, canvas, doc):
        self.footer(canvas, doc)
        canvas.saveState()
        y = letter[1] - 0.6 * inch
        canvas.setFont("Serif-Italic", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(self.leftMargin, y, self.header)
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.6)
        canvas.line(self.leftMargin, y - 5, letter[0] - self.rightMargin, y - 5)
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name in ("h1", "h2"):
            level = 0 if flowable.style.name == "h1" else 1
            text = flowable.getPlainText()
            key = f"h{id(flowable)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
            self.notify("TOCEntry", (level, text, self.page, key))


def grid(data, widths, header=True, extra=()):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    cmds = [
        ("GRID", (0, 0), (-1, -1), 0.5, RULE), ("FONTNAME", (0, 0), (-1, -1), "Serif"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    if header:
        cmds.append(("BACKGROUND", (0, 0), (-1, 0), GREY))
    t.setStyle(TableStyle(cmds + list(extra)))
    return t


# ------------------------------------------------------------------ derived data
CASE_RANGE = re.compile(r"(TC-[A-Z]+-)(\d{2}) to (?:TC-[A-Z]+-)?(\d{2})")


def dependencies(text: str, ids) -> set[str]:
    """Case IDs named in a Dependency field, expanding ranges such as "TC-API-01 to TC-API-09"."""
    found = set(CASE_REF.findall(text))
    for prefix, lo, hi in CASE_RANGE.findall(text):
        found |= {f"{prefix}{n:02d}" for n in range(int(lo), int(hi) + 1)}
    return {d for d in found if d in ids}


# Bottom-up run order: storage, then extraction, service, model, app session, and end to end.
STAGES = ["DB", "FX", "API", "ML", "SC", "UC", "CA", "NF", "INT"]


def compact(ids: list[str]) -> str:
    """'3.4.1.3.1, 3.4.1.3.2, ... 3.4.1.3.30' -> '3.4.1.3.1 – 3.4.1.3.30' for runs of three or more."""
    out, run = [], []

    def flush():
        out.append(f"{run[0]} – {run[-1]}" if len(run) >= 3 else ", ".join(run))

    for r in ids:
        if run and r.rsplit(".", 1)[0] == run[-1].rsplit(".", 1)[0] and "." in r and \
                int(r.rsplit(".", 1)[1]) == int(run[-1].rsplit(".", 1)[1]) + 1:
            run.append(r)
        else:
            if run:
                flush()
            run = [r]
    if run:
        flush()
    return ", ".join(out)


def merged_rows(requirements, by_req):
    """Rows of the requirement matrix: consecutive siblings with the same cases are merged."""
    rows = []
    for r in requirements:
        cs = by_req[r["id"]]
        parent = r["id"].rsplit(".", 1)[0]
        if rows and rows[-1][3] == parent and [c["id"] for c in rows[-1][2]] == [c["id"] for c in cs]:
            rows[-1][0].append(r["id"])
            rows[-1][1].append(r["text"])
        else:
            rows.append(([r["id"]], [r["text"]], cs, parent))
    rows = collapse_long_runs(rows, requirements, by_req)
    return [(ids, texts, cs) for ids, texts, cs, _ in rows]


def collapse_long_runs(rows, requirements, by_req, minimum=10):
    """Ten or more siblings (the 30 per-feature requirements) become one row; a case that covers only
    some of them is listed with those requirement numbers, so the row stays exact."""
    siblings = defaultdict(list)
    for r in requirements:
        siblings[r["id"].rsplit(".", 1)[0]].append(r)
    out, done = [], set()
    for row in rows:
        parent = row[3]
        group = siblings[parent]
        if len(group) < minimum:
            out.append(row)
            continue
        if parent in done:
            continue
        done.add(parent)
        ids = [r["id"] for r in group]
        cases = {}
        for r in group:
            for c in by_req[r["id"]]:
                cases.setdefault(c["id"], (c, []))[1].append(r["id"])
        labelled = []
        for c, covered in cases.values():
            note = "all" if covered == ids else ", ".join(x.rsplit(".", 1)[1] for x in covered)
            labelled.append({**c, "id": f"{c['id']} ({note})"})
        out.append((ids, [r["text"] for r in group], labelled, parent))
    return out


def case_order(cases):
    """Dependency (topological) order, stable with respect to the YAML order."""
    ids = [c["id"] for c in cases]
    deps = {c["id"]: dependencies(c["dependency"], ids) - {c["id"]} for c in cases}
    done, out = set(), []

    def visit(i, stack=()):
        if i in done:
            return
        if i in stack:
            raise ValueError(f"dependency cycle through {i}")
        for d in deps[i]:
            visit(d, stack + (i,))
        done.add(i)
        out.append(i)

    stage = {k: n for n, k in enumerate(STAGES)}
    for i in sorted(ids, key=lambda i: stage.get(i.split("-")[1], len(STAGES))):
        visit(i)
    return out, deps


def p1_suite(cases):
    """P1 cases in an order that respects their dependencies, including those inherited through P2 cases."""
    order, deps = case_order(cases)
    by_id = {c["id"]: c for c in cases}
    return [by_id[i] for i in order if by_id[i]["priority"] == "P1"], deps


# ------------------------------------------------------------------ sections
def title_page(story, s, meta, n_cases, n_reqs):
    story += [Spacer(1, 1.6 * inch), Paragraph(meta["title"], s["title"]), Spacer(1, 14),
              Paragraph(meta["subtitle"], s["subtitle"]), Spacer(1, 10)]
    rule = Table([[""]], colWidths=[3.2 * inch], rowHeights=[2])
    rule.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 1, colors.black), ("FONTNAME", (0, 0), (-1, -1), "Serif")]))
    story += [rule, Spacer(1, 18), Paragraph(meta["course"], s["course"]), Spacer(1, 26)]
    story += [Paragraph(a, s["center"]) for a in meta["authors"]]
    story += [Spacer(1, 24), Paragraph(f"Baseline: {meta['baseline']}.", s["note"]), Spacer(1, 36)]
    box = [
        Paragraph(f'<font color="#1F4E79"><b>{meta["revision"]} · {meta["date"]}</b></font>', s["cell"]),
        Spacer(1, 4),
        Paragraph(f"First issue. {n_cases} test cases cover all {n_reqs} functional, non-functional, and "
                  "interaction requirements of Requirements Book Rev 2. Requirements struck in Rev 2 are "
                  "listed in Section 6 and are not tested.", s["cell"]),
    ]
    t = Table([[box]], colWidths=[5.6 * inch])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    story += [t, NextPageTemplate("body"), PageBreak()]


def contents(story, s):
    story.append(Paragraph("Contents", ParagraphStyle("ct", parent=s["h1"], keepWithNext=0)))
    toc = TableOfContents(dotsMinLevel=0)
    toc.levelStyles = [s["toc1"], s["toc2"]]
    story += [toc, PageBreak()]


def introduction(story, s, spec, reqs, cases):
    b = s["body"]
    story.append(Paragraph("1. Introduction", s["h1"]))
    story.append(Paragraph("1.1 Purpose", s["h2"]))
    story.append(Paragraph(
        "This document specifies the test cases that verify Touchalytics Phase 2: flexible swipe use "
        "cases, 30-feature extraction, offline-safe logging, the MySQL store, the REST service, the "
        "retrained classifier, and continuous authentication. Each case states what it depends on, the "
        "exact input, the steps, and the observable result that decides pass or fail. Section 5 traces "
        "every requirement to the cases that verify it.", b))
    story.append(Paragraph("1.2 Scope", s["h2"]))
    n_reqs = sum(len(x["requirements"]) for x in reqs["sections"])
    story.append(Paragraph(
        f"The baseline is Requirements Book Rev 3, Sections 2–10 ({n_reqs} requirements), and the "
        "Software Design Document, Revision 2. Behavior the design adds to the requirements is tested through the "
        "requirement it implements, with the design section cited. Decisions D1–D12 in "
        "<font face=\"Mono\" size=\"-1\">docs/decisions.md</font> fix behavior the requirements leave "
        "open or that the team changed, such as the per-user Isolation Forest that replaces the SVM (D12); cases that rely on "
        "a decision name it.", b))
    story.append(Paragraph("1.3 References", s["h2"]))
    refs = [
        "Touchalytics Phase 2 Software Requirements Book, Rev 3, November 26, 2026.",
        "Touchalytics Phase 2 Software Design Document, Revision 2, November 26, 2026.",
        "<font face=\"Mono\" size=\"-1\">api/openapi.yaml</font> (REST contract), "
        "<font face=\"Mono\" size=\"-1\">db/schema.sql</font> (database schema).",
        "<font face=\"Mono\" size=\"-1\">docs/feature-definitions.md</font> (exact feature formulas and the "
        "worked example), <font face=\"Mono\" size=\"-1\">docs/decisions.md</font> (D1–D12).",
        "EE418 test-case rubric (<font face=\"Mono\" size=\"-1\">docs/course/test_cases_rubric.xlsx</font>).",
    ]
    for i, r in enumerate(refs, 1):
        story.append(Paragraph(f"<b>1.3.{i}.</b> {r}", s["left"]))

    story.append(Paragraph("1.4 Test Case Format", s["h2"]))
    story.append(Paragraph(
        "Every case is a table with the fields below. IDs have the form TC-<i>AREA</i>-<i>nn</i>, where "
        "the area matches a requirements section, so a case's ID shows what it verifies.", b))
    fields = [
        ("Case ID", "Unique identifier, e.g. TC-CA-01. Never reused."),
        ("Title", "What the case shows, stated as the expected behavior."),
("Classification", "Shown under the title: priority, test level, method (automated or manual), "
                           "environment, and status."),
        ("Requirements", "Requirement numbers verified. Every number appears in the Section 5 matrix."),
        ("Dependency", "Cases that must pass first, and the setup or fixtures needed."),
        ("Input Specification", "The exact data used: values, fixtures (F1–F7), and configuration."),
        ("Test Steps", "Numbered actions, specific enough for another team member to repeat."),
        ("Expected Output", "Observable results that decide pass or fail. Any deviation is a failure."),
    ]
    story.append(grid([[Paragraph("<b>Field</b>", s["cell"]), Paragraph("<b>Content</b>", s["cell"])]] +
                      [[Paragraph(f"<b>{a}</b>", s["cell"]), Paragraph(t, s["cell"])] for a, t in fields],
                      [1.5 * inch, 5.2 * inch]))
    story.append(Spacer(1, 8))
    areas = [[Paragraph("<b>Area</b>", s["cell"]), Paragraph("<b>Requirements section</b>", s["cell"]),
              Paragraph("<b>Cases</b>", s["cell"])]]
    count = defaultdict(int)
    for c in cases:
        count[c["id"].split("-")[1]] += 1
    for key, sec in spec["sections"].items():
        areas.append([Paragraph(f"TC-{key}", s["cell"]), Paragraph(f"§{sec['req']} {sec['title']}", s["cell"]),
                      Paragraph(str(count[key]), s["cell"])])
    story.append(KeepTogether(grid(areas, [1.0 * inch, 4.7 * inch, 1.0 * inch])))

    story.append(Paragraph("1.5 Priority", s["h2"]))
    story.append(Paragraph(
        "Priority orders execution and decides what blocks a demo. The critical path is the sequence a "
        "swipe follows from the finger to the lock decision; a fault anywhere on it makes every later "
        "result meaningless, so P1 cases run first and must all pass (Section 4).", b))
    story.append(grid([[Paragraph("<b>Priority</b>", s["cell"]), Paragraph("<b>Meaning</b>", s["cell"]),
                        Paragraph("<b>Cases</b>", s["cell"])]] +
                      [[Paragraph(f"<b>{p['id']}</b> {p['name']}", s["cell"]), Paragraph(md(p["text"]), s["cell"]),
                        Paragraph(str(sum(c["priority"] == p["id"] for c in cases)), s["cell"])]
                       for p in spec["priorities"]],
                      [1.3 * inch, 4.6 * inch, 0.8 * inch]))
    story.append(Paragraph("1.6 Test Levels", s["h2"]))
    story.append(grid([[Paragraph("<b>Level</b>", s["cell"]), Paragraph("<b>Meaning</b>", s["cell"]),
                        Paragraph("<b>Cases</b>", s["cell"])]] +
                      [[Paragraph(l["id"], s["cell"]), Paragraph(md(l["text"]), s["cell"]),
                        Paragraph(str(sum(c["level"] == l["id"] for c in cases)), s["cell"])]
                       for l in spec["levels"]],
                      [1.3 * inch, 4.6 * inch, 0.8 * inch]))
    auto = sum(c["method"] == "Automated" for c in cases)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"{auto} of {len(cases)} cases are automated and run with pytest (service, database, trainer) or "
        "Gradle (app). The rest need a person, a phone, or judgement, and are run from this document. "
        "<b>Status</b> records whether the automated test exists yet: <i>Implemented</i> cases already run "
        "in <font face=\"Mono\" size=\"-1\">tests/</font>, <i>Partially implemented</i> cases have some of "
        "their checks there, and <i>Planned</i> cases are written with the code they test.", b))


def environment(story, s, spec):
    story.append(Paragraph("2. Test Environment and Fixtures", s["h1"]))
    story.append(Paragraph("2.1 Environments", s["h2"]))
    story.append(Paragraph(
        "All real-finger data comes from one phone (decision D11): emulator strokes have constant "
        "pressure and mouse-like motion, so they are used only for functional tests, never for accuracy.",
        s["body"]))
    story.append(grid([[Paragraph("<b>ID</b>", s["cell"]), Paragraph("<b>Name</b>", s["cell"]),
                        Paragraph("<b>Setup</b>", s["cell"])]] +
                      [[Paragraph(f"<b>{e['id']}</b>", s["cell"]), Paragraph(e["name"], s["cell"]),
                        Paragraph(md(e["text"]), s["cell"])] for e in spec["environments"]],
                      [0.5 * inch, 1.3 * inch, 4.9 * inch]))
    story.append(Paragraph("2.2 Shared Fixtures", s["h2"]))
    story.append(Paragraph(
        "Fixtures are defined once and referenced by ID from the Input Specification of each case. "
        "Generated fixtures use seed 42, so every run sees the same data. Real swipe data (F6) stays in "
        "the git-ignored <font face=\"Mono\" size=\"-1\">data/</font> directory (Req 9.4).", s["body"]))
    story.append(grid([[Paragraph("<b>ID</b>", s["cell"]), Paragraph("<b>Name</b>", s["cell"]),
                        Paragraph("<b>Content</b>", s["cell"])]] +
                      [[Paragraph(f"<b>{f['id']}</b>", s["cell"]), Paragraph(f["name"], s["cell"]),
                        Paragraph(md(f["text"]), s["cell"])] for f in spec["fixtures"]],
                      [0.5 * inch, 1.3 * inch, 4.9 * inch]))


def case_table(c, s, prio_names):
    label = lambda t: Paragraph(f"<b>{t}</b>", s["cell"])
    steps = "<br/>".join(f"{i}. {md(x)}" for i, x in enumerate(c["steps"], 1))
    expected = [Paragraph(md(x), s["cell"], bulletText="•") for x in c["expected"]]
    cls = (f"<b>{c['priority']}</b> {prio_names[c['priority']]} · {c['level']} · {c['method']} · "
           f"Env {c['environment']} · <i>{c['status']}</i>")
    rows = [
        [Paragraph(f'<font color="#1F4E79"><b>{c["id"]}</b></font>', s["cellb"]),
         [Paragraph(f'<font color="#1F4E79"><b>{md(c["title"])}</b></font>', s["cellb"]),
          Paragraph(cls, s["tiny"])]],
        [label("Requirements"), Paragraph(compact(c["requirements"]), s["cell"])],
        [label("Dependency"), Paragraph(md(c["dependency"]), s["cell"])],
        [label("Input Specification"), Paragraph(md(c["input"]), s["cell"])],
        [label("Test Steps"), Paragraph(steps, s["cell"])],
        [label("Expected Output"), expected],
    ]
    t = Table(rows, colWidths=[1.2 * inch, 5.5 * inch])
    head = P1_FILL if c["priority"] == "P1" else GREY
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, RULE), ("BOX", (0, 0), (-1, -1), 0.9, NAVY),
        ("BACKGROUND", (0, 0), (-1, 0), head), ("BACKGROUND", (0, 1), (0, -1), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def test_cases(story, s, spec, reqs, cases):
    story.append(PageBreak())
    story.append(Paragraph("3. Test Cases", s["h1"]))
    story.append(Paragraph(
        "Cases are grouped by the requirements section they mainly verify; a case may also verify "
        "requirements from other sections, as listed in its Requirements row. The line under each title "
        "gives priority, level, method, environment, and status; a shaded header marks a P1 "
        "(critical-path) case.", s["body"]))
    prio_names = {p["id"]: p["name"] for p in spec["priorities"]}
    kinds = {x["id"]: x["kind"] for x in reqs["sections"]}
    for n, (key, sec) in enumerate(spec["sections"].items(), 1):
        group = [c for c in cases if c["id"].split("-")[1] == key]
        story.append(Paragraph(f"3.{n} {sec['title']} (Requirements §{sec['req']})", s["h2"]))
        p1 = sum(c["priority"] == "P1" for c in group)
        story.append(Paragraph(
            f"{len(group)} cases, {p1} of them P1. Requirement type: {kinds[sec['req']].lower()}.", s["body"]))
        for c in group:
            story += [KeepTogether([case_table(c, s, prio_names)]), Spacer(1, 7)]


def critical_path(story, s, cases):
    story.append(Paragraph("4. Critical-Path Suite", s["h1"]))
    suite, deps = p1_suite(cases)
    story.append(Paragraph(
        f"The {len(suite)} P1 cases below run first, in this order, which respects every dependency. "
        "Together they follow a stroke through the whole system and guard data integrity and security. "
        "A failure stops the suite: later cases depend on the earlier ones, and the demo and the real "
        "data collection (F6) do not start until all of them pass.", s["body"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["small"]) for h in ("#", "Case", "Title", "Level", "Env", "Depends on")]]
    for i, c in enumerate(suite, 1):
        rows.append([Paragraph(str(i), s["small"]), Paragraph(f"<b>{c['id']}</b>", s["small"]),
                     Paragraph(md(c["title"]), s["small"]), Paragraph(c["level"], s["small"]),
                     Paragraph(c["environment"], s["small"]),
                     Paragraph(", ".join(sorted(deps[c["id"]])) or "—", s["small"])])
    story.append(grid(rows, [0.25 * inch, 0.75 * inch, 3.65 * inch, 0.7 * inch, 0.5 * inch, 0.85 * inch],
                      extra=TIGHT))


def traceability(story, s, spec, reqs, cases):
    story.append(Paragraph("5. Traceability Matrix", s["h1"]))
    by_req = defaultdict(list)
    for c in cases:
        for r in c["requirements"]:
            by_req[r].append(c)
    story.append(Paragraph("5.1 Coverage Summary", s["h2"]))
    total_r = sum(len(x["requirements"]) for x in reqs["sections"])
    story.append(Paragraph(
        f"Every one of the {total_r} requirements is verified by at least one case, and every case "
        "verifies at least one requirement. The matrix is generated from the same data as Section 3, and "
        "an automated check (<font face=\"Mono\" size=\"-1\">tests/test_test_cases.py</font>) fails the "
        "build if a requirement loses its last case, a case cites a requirement that does not exist or "
        "was struck, or a dependency names a missing case.", s["body"]))
    head = ["Section", "Type", "Reqs", "Covered", "Cases", "P1 cases"]
    rows = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in head]]
    tot = [0, 0]
    for sec in reqs["sections"]:
        ids = [r["id"] for r in sec["requirements"]]
        covered = sum(1 for r in ids if by_req[r])
        sec_cases = {c["id"] for r in ids for c in by_req[r]}
        p1 = {c["id"] for r in ids for c in by_req[r] if c["priority"] == "P1"}
        tot[0] += len(ids)
        tot[1] += covered
        rows.append([Paragraph(f"§{sec['id']} {sec['title']}", s["cell"]), Paragraph(sec["kind"], s["cell"]),
                     Paragraph(str(len(ids)), s["cell"]), Paragraph(str(covered), s["cell"]),
                     Paragraph(str(len(sec_cases)), s["cell"]), Paragraph(str(len(p1)), s["cell"])])
    rows.append([Paragraph("<b>Total</b>", s["cell"]), Paragraph("", s["cell"]),
                 Paragraph(f"<b>{tot[0]}</b>", s["cell"]), Paragraph(f"<b>{tot[1]} (100%)</b>" if tot[0] == tot[1]
                                                                    else f"<b>{tot[1]}</b>", s["cell"]),
                 Paragraph(f"<b>{len(cases)}</b>", s["cell"]),
                 Paragraph(f"<b>{sum(c['priority'] == 'P1' for c in cases)}</b>", s["cell"])])
    story.append(grid(rows, [2.6 * inch, 1.1 * inch, 0.6 * inch, 0.9 * inch, 0.6 * inch, 0.9 * inch],
                      extra=[("BACKGROUND", (0, -1), (-1, -1), LIGHT)]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "Cases are counted once per section they touch, so the Cases column sums to more than the total. "
        "Redundancy is kept low: where several cases cite one requirement, each checks a different "
        "aspect or level (for example, the window logic in a unit test, TC-CA-01, and the lock "
        "experience on the phone, TC-CA-05).", s["body"]))

    story.append(Paragraph("5.2 Requirement to Test Case", s["h2"]))
    story.append(Paragraph("Bold case IDs are P1. Consecutive sibling requirements verified by the same "
                           "cases share a row (e.g. the per-feature requirements of §3.4.1.3). Requirement "
                           "wording is abbreviated; the Requirements Book is authoritative.", s["body"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["small"]) for h in ("Req", "Requirement", "Test cases")]]
    extra = []
    for sec in reqs["sections"]:
        extra += [("SPAN", (0, len(rows)), (-1, len(rows))), ("BACKGROUND", (0, len(rows)), (-1, len(rows)), LIGHT)]
        rows.append([Paragraph(f'<font color="#1F4E79"><b>§{sec["id"]} {sec["title"]}</b></font> '
                               f'<i>({sec["kind"]})</i>', s["small"]), "", ""])
        for ids, texts, cs in merged_rows(sec["requirements"], by_req):
            cs = ", ".join(f"<b>{c['id']}</b>" if c["priority"] == "P1" else c["id"] for c in cs)
            rid = f"{ids[0]} – {ids[-1]}" if len(ids) > 1 else ids[0]
            if len(ids) >= 10:
                texts = [f"{len(ids)} named features: " + ", ".join(x[0].lower() + x[1:] for x in texts)]
            rows.append([Paragraph(rid, s["small"]), Paragraph("; ".join(md(x) for x in texts), s["small"]),
                         Paragraph(cs or '<font color="red">NOT COVERED</font>', s["small"])])
    story.append(grid(rows, [1.05 * inch, 3.6 * inch, 2.05 * inch], extra=extra + TIGHT))
    story.append(Spacer(1, 4))
    story.append(Paragraph("The reverse direction, test case to requirements, is the Requirements row of "
                           "each case in Section 3.", s["body"]))


def notes(story, s, reqs):
    story.append(Paragraph("6. Excluded Requirements and Deviations", s["h1"]))
    story.append(Paragraph("6.1 Requirements Struck in Rev 2", s["h2"]))
    story.append(Paragraph(
        "Following instructor feedback, Rev 2 removed the testing and verification content from the "
        "requirements. These items are therefore not requirements and are not traced, but the testing "
        "they described is carried by this document instead.", s["body"]))
    story.append(grid([[Paragraph("<b>Req</b>", s["cell"]), Paragraph("<b>Struck content</b>", s["cell"]),
                        Paragraph("<b>Where it is covered now</b>", s["cell"])]] +
                      [[Paragraph(r["id"], s["cell"]), Paragraph(md(r["text"]), s["cell"]),
                        Paragraph(COVERED_BY.get(r["id"], "—"), s["cell"])] for r in reqs["removed"]],
                      [0.6 * inch, 3.0 * inch, 3.1 * inch]))
    story.append(Paragraph("6.2 Known Deviations", s["h2"]))
    items = [
        "<b>Req 9.7.2, compileSdk.</b> The requirement names compileSdk 34 (the Phase 1 target). The "
        "updated Phase 1 baseline the team received builds with compileSdk 36 and targetSdk 36; minSdk "
        "is 24 as required. TC-NF-09 checks minSdk and records the difference. The requirement should "
        "be amended to \"the Phase 1 baseline's compileSdk\".",
        "<b>Req 9.3.1, HTTPS.</b> During development and data collection the service runs only on the "
        "evaluation laptop, reached over USB with <font face=\"Mono\" size=\"-1\">adb reverse</font>, so "
        "no traffic crosses a network. TC-NF-03 applies once the service is deployed beyond localhost; "
        "until then it is recorded as not applicable, with that reason.",
        "<b>Req 9.1.1, first verification call.</b> The first authentication after a user reaches 50 "
        "strokes includes one retrain (SDD 11.3) and may exceed 500 ms. TC-NF-01 measures it and "
        "reports it separately.",
    ]
    for i, t in enumerate(items, 1):
        story.append(Paragraph(f"<b>6.2.{i}.</b> {t}", s["body"]))
    story.append(Paragraph("6.3 Reporting Results", s["h2"]))
    story.append(Paragraph(
        "Automated cases report through pytest and Gradle; their output is attached to the pull request "
        "that changes the code under test. Manual cases are recorded with the case ID, the date, the "
        "build (git commit), the tester, pass or fail, and for a failure the observed output. A failed "
        "P1 case blocks merging until it passes.", s["body"]))


COVERED_BY = {
    "3.4.3": "TC-FX-01 and TC-FX-06 (extractor against the worked example and the reference)",
    "9.1.3": "TC-NF-01 and TC-NF-02 (measurement procedure and limits)",
    "9.2.2": "TC-NF-02 with fixture F5 (50 users × 2,000 strokes)",
    "9.6.2": "TC-SC-05, TC-SC-06, and TC-NF-08 (network loss and restarts)",
    "9.7.3": "Automated cases run with pytest and Gradle (Section 1.6)",
}


def build(out: Path = DEFAULT_OUT) -> Path:
    register_fonts()
    s = styles()
    reqs, spec = load()
    cases = spec["cases"]
    n_reqs = sum(len(x["requirements"]) for x in reqs["sections"])
    doc = Doc(out, f"{spec['meta']['title']}   |   {spec['meta']['subtitle']}")
    story = []
    title_page(story, s, spec["meta"], len(cases), n_reqs)
    contents(story, s)
    introduction(story, s, spec, reqs, cases)
    environment(story, s, spec)
    test_cases(story, s, spec, reqs, cases)
    critical_path(story, s, cases)
    traceability(story, s, spec, reqs, cases)
    notes(story, s, reqs)
    doc.multiBuild(story)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT))
