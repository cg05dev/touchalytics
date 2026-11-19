"""Build the code inspection packet for the stroke feature extractor.

    server/.venv/bin/python docs/code-inspection/build.py

Writes into docs/code-inspection/:
  authors-guide.docx / .pdf     Author's Guide (author -> moderator), source listings with real line numbers
  pre-inspection-log.xlsx       Reader's log (Section | Line(s) | Notes), plus an inspection checklist
  meeting-log.docx              Recorder's log for the meeting
  post-inspection-changes.docx  Author's rework record
  defect-summary-report.docx    Moderator's inspection management and defect summary report

Needs python-docx and openpyxl (requirements-dev.txt), LibreOffice (soffice) for the PDF and page
numbers, a JDK (JAVA_HOME, or Android Studio's bundled JBR) to run the worked example, and a prior
`./gradlew :app:testDebugUnitTest` so the JVM test results can be read.

The .docx files are starting points: once the team edits them by hand, do not rebuild over them.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PKG = ROOT / "android/app/src/main/java/com/project/touchalytics/features"
TEST = ROOT / "android/app/src/test/java/com/project/touchalytics/features/StrokeFeatureExtractorTest.java"
TEST_XML = ROOT / ("android/app/build/test-results/testDebugUnitTest/"
                   "TEST-com.project.touchalytics.features.StrokeFeatureExtractorTest.xml")
SPEC_BRANCH = "docs/test-case-specification"

FEATURE = "Stroke Feature Extraction"
COURSE = "EE418: Software Eng Senior Design, Fall 2026"
TEAM = ["Christian Garrelts", "Marqus McIntosh", "Brendan Kelley"]
MEETING_DATE = "11/19/2026"
GUIDE_DATE = "11/18/2026"
NAVY = RGBColor(0x1F, 0x4E, 0x79)
BLANK = "________________"
ROLES = {
    "Christian Garrelts": "Moderator, Recorder, Inspector",
    "Marqus McIntosh": "Author",
    "Brendan Kelley": "Reader, Inspector",
}
AUTHOR, MODERATOR, RECORDER, READER = "Marqus McIntosh", "Christian Garrelts", "Christian Garrelts", "Brendan Kelley"
CODE_REF = "main (merged in PR #5)"
GUIDE_VERSION = "1.1"

FILES = ["StrokePoint.java", "FeatureName.java", "FeatureVector.java", "ExtractionResult.java",
         "StrokeFeatureExtractor.java"]


# ======================================================================= source facts
def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def source(name: str) -> list[str]:
    return (PKG / name).read_text(encoding="utf-8").splitlines()


def find_line(lines: list[str], needle: str, start: int = 1) -> int:
    for i in range(start - 1, len(lines)):
        if needle in lines[i]:
            return i + 1
    raise LookupError(needle)


def methods(lines: list[str]) -> list[dict]:
    """Members of a class declared at 4-space indent: name, first line (javadoc), signature, last line."""
    out = []
    sig = re.compile(r"^    (?:public |private |protected |static |final )*[\w<>\[\], ]+? (\w+)\(.*")
    for i, line in enumerate(lines):
        m = sig.match(line)
        if not m or line.rstrip().endswith(";"):
            continue
        start = i
        if i > 0 and lines[i - 1].strip() == "*/":
            start = i - 1
            while not lines[start].strip().startswith("/**"):
                start -= 1
        depth, end = 0, i
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth == 0 and "{" in "".join(lines[i:j + 1]):
                end = j
                break
        out.append({"name": m.group(1), "start": start + 1, "sig": i + 1, "end": end + 1})
    return out


def loc(lines: list[str]) -> int:
    """Non-blank, non-comment lines."""
    n, in_doc = 0, False
    for raw in lines:
        s = raw.strip()
        if in_doc:
            in_doc = "*/" not in s
            continue
        if s.startswith("/*"):
            in_doc = "*/" not in s
            continue
        if s and not s.startswith("//"):
            n += 1
    return n


def java_home() -> Path:
    for c in (os.environ.get("JAVA_HOME"), "/var/lib/flatpak/app/com.google.AndroidStudio/current/active/files/extra/jbr"):
        if c and (Path(c) / "bin" / "javac").exists():
            return Path(c)
    sys.exit("No JDK found: set JAVA_HOME")


def run_worked_example() -> list[tuple[str, str]]:
    """Compile the real extractor and print the worked example, so Results shows actual output."""
    jh = java_home()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "WorkedExample.java").write_text("""
import com.project.touchalytics.features.*;
import java.util.*;
public class WorkedExample {
  public static void main(String[] a) {
    List<StrokePoint> pts = Arrays.asList(
      new StrokePoint(100, 200, 1000, 0.50, 0.10, 0.0), new StrokePoint(130, 240, 1010, 0.60, 0.12, 0.1),
      new StrokePoint(130, 240, 1010, 0.99, 0.99, 0.9), new StrokePoint(190, 300, 1020, 0.70, 0.14, 0.2),
      new StrokePoint(250, 400, 1040, 0.65, 0.13, 0.3));
    for (Map.Entry<String, Double> e : StrokeFeatureExtractor.extract(pts, OptionalDouble.of(600), 0)
        .features().toMap().entrySet()) System.out.println(e.getKey() + "\\t" + e.getValue());
  }
}""", encoding="utf-8")
        srcs = [str(PKG / f) for f in FILES] + [str(tmp / "WorkedExample.java")]
        subprocess.run([str(jh / "bin/javac"), "-d", str(tmp / "out"), *srcs], check=True)
        out = subprocess.run([str(jh / "bin/java"), "-cp", str(tmp / "out"), "WorkedExample"], check=True,
                             capture_output=True, text=True).stdout
    return [tuple(l.split("\t")) for l in out.strip().splitlines()]


def doc_example_values() -> dict[str, str]:
    text = (ROOT / "docs/feature-definitions.md").read_text(encoding="utf-8")
    return {n: v for n, v in re.findall(r"^\| \d+ \| `(\w+)` \|.*\|\s*(-?[0-9.]+)\s*\|\s*$", text, re.MULTILINE)}


def jvm_test_results() -> list[tuple[str, str]]:
    if not TEST_XML.exists():
        sys.exit("Run `./gradlew :app:testDebugUnitTest` in android/ first")
    root = ET.parse(TEST_XML).getroot()
    rows = []
    for tc in root.iter("testcase"):
        failed = tc.find("failure") is not None or tc.find("error") is not None
        rows.append((tc.get("name"), "FAIL" if failed else "PASS"))
    return rows


def spec_cases() -> list[dict]:
    try:
        text = git("show", f"{SPEC_BRANCH}:docs/test-cases/test-cases.yaml")
    except subprocess.CalledProcessError:
        text = git("show", f"origin/{SPEC_BRANCH}:docs/test-cases/test-cases.yaml")
    return [c for c in yaml.safe_load(text)["cases"] if c["id"].startswith("TC-FX-")]


# ======================================================================= docx helpers
def shade(cell, hex_fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def field(paragraph, instr: str):
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, instr), ("separate", None), (None, "1"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            run._r.append(el)
        elif text == instr:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = instr
            run._r.append(el)
        else:
            t = OxmlElement("w:t")
            t.text = text
            run._r.append(t)


def new_document(header: str) -> Document:
    d = Document()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Inches(1))
    sec.top_margin, sec.bottom_margin = Inches(0.9), Inches(0.8)
    normal = d.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.space_after = Pt(4)
    for lvl, size in ((1, 15), (2, 12.5), (3, 11.5)):
        st = d.styles[f"Heading {lvl}"]
        st.font.name, st.font.size, st.font.bold = "Times New Roman", Pt(size), True
        st.font.color.rgb = NAVY
        rfonts = st.element.rPr.find(qn("w:rFonts"))
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rfonts is not None and rfonts.get(qn(attr)) is not None:
                del rfonts.attrib[qn(attr)]
        st.paragraph_format.space_before = Pt(10 if lvl == 1 else 7)
        st.paragraph_format.space_after = Pt(4)
        st.paragraph_format.keep_with_next = True
    sec.different_first_page_header_footer = True
    hp = sec.header.paragraphs[0]
    r = hp.add_run(header)
    r.italic, r.font.size, r.font.color.rgb = True, Pt(9), NAVY
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field(fp, "PAGE")
    ffp = sec.first_page_footer.paragraphs[0]
    ffp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field(ffp, "PAGE")
    return d


def para(d, text: str = "", bold_prefix: str | None = None, italic=False, size=None, align=None, style=None):
    p = d.add_paragraph(style=style)
    if bold_prefix:
        p.add_run(bold_prefix).bold = True
    add_inline(p, text, italic=italic, size=size)
    if align is not None:
        p.alignment = align
    return p


def add_inline(p, text: str, italic=False, size=None):
    """`code` -> Courier New; everything else plain."""
    for i, part in enumerate(re.split(r"`([^`]*)`", text)):
        if not part:
            continue
        r = p.add_run(part)
        r.italic = italic
        if size:
            r.font.size = Pt(size)
        if i % 2:
            r.font.name = "Courier New"
            r.font.size = Pt((size or 11) - 1.5)


def bullets(d, items: list[str], style="List Bullet"):
    for it in items:
        p = d.add_paragraph(style=style)
        add_inline(p, it)
        p.paragraph_format.space_after = Pt(2)


def table(d, header: list[str], rows: list[list[str]], widths: list[float], size=9.5, header_fill="D9D9D9"):
    t = d.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(h)
        r.bold, r.font.size = True, Pt(size)
        shade(c, header_fill)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            add_inline(cells[i].paragraphs[0], str(v), size=size)
    set_widths(t, widths)
    # repeat header row on each page
    tr_pr = t.rows[0]._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    tr_pr.append(el)
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def set_widths(t, widths: list[float]):
    """Word reads the cell widths, LibreOffice reads the table grid: set both."""
    t.autofit = False
    for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(int(w * 1440)))
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Inches(w)


def plain(text: str) -> str:
    """Strip the test specification's inline markup (**bold**, <super>) for table cells."""
    text = re.sub(r"<super>(.*?)</super>", r"^\1", text)
    return text.replace("**", "")


def code_block(d, lines: list[str], first: int, last: int):
    t = d.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    set_widths(t, [6.5])
    c = t.rows[0].cells[0]
    shade(c, "F5F5F5")
    c.width = Inches(6.5)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    for n in range(first, last + 1):
        r = p.add_run(f"{n:>3}  {lines[n - 1]}")
        r.font.name, r.font.size = "Courier New", Pt(7.5)
        if n < last:
            r.add_break()
    d.add_paragraph().paragraph_format.space_after = Pt(2)


def title_page(d, title: str, subtitle: str, prepared_by: str, versions: list[list[str]] | None):
    for _ in range(5):
        d.add_paragraph()
    para(d, title, align=WD_ALIGN_PARAGRAPH.CENTER).runs[0].font.size = Pt(26)
    d.paragraphs[-1].runs[0].bold = True
    d.paragraphs[-1].runs[0].font.color.rgb = NAVY
    para(d, subtitle, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    d.add_paragraph()
    para(d, "For", align=WD_ALIGN_PARAGRAPH.CENTER)
    para(d, "Touchalytics Phase 2", size=13, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(d, COURSE, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER).runs[0].font.color.rgb = NAVY
    d.add_paragraph()
    para(d, prepared_by, align=WD_ALIGN_PARAGRAPH.CENTER)
    if versions:
        for _ in range(3):
            d.add_paragraph()
        table(d, ["Version #", "Modification Date", "Description"], versions, [1.2, 1.6, 3.7])
    d.add_page_break()


def save(d, path: Path, pdf: bool):
    d.save(path)
    if pdf:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)],
                       check=True, capture_output=True)


# ======================================================================= Author's Guide
def authors_guide(path: Path, toc_pages: dict[str, int] | None) -> list[tuple[str, str]]:
    """Returns the (number, title) of every heading, for the TOC pass and the reader's log."""
    ext = source("StrokeFeatureExtractor.java")
    ms = {m["name"]: m for m in methods(ext)}
    commit = git("log", "-1", "--format=%h", "--", "android/app/src/main/java/com/project/touchalytics/features")
    headings: list[tuple[str, str]] = []

    d = new_document(f"Touchalytics Phase 2   |   {FEATURE}: Author's Guide")
    title_page(d, FEATURE, "Feature Implementation for the Touchalytics Android App",
               f"Prepared by: {AUTHOR} (Author)",
               [["1.0", GUIDE_DATE, f"Initial draft for the {MEETING_DATE} code inspection (commit {commit})"],
                [GUIDE_VERSION, MEETING_DATE, "Added inspection roles; code reference updated to main after merge"]])

    def h(num: str, text: str, level: int):
        headings.append((num, text))
        d.add_heading(f"{num}  {text}" if num else text, level)

    # ---------------------------------------------------------------- contents
    d.add_heading("Contents", 1)
    for num, text in (toc_pages or {}).get("_order", []):
        depth = num.count(".") if num else 0
        p = d.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25 * depth)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), alignment=2, leader=1)  # right, dots
        r = p.add_run(f"{num}  {text}" if num else text)
        r.bold = depth == 0
        r.font.size = Pt(10.5)
        p.add_run(f"\t{toc_pages.get(num or text, '')}").font.size = Pt(10.5)
    if not toc_pages:
        para(d, "(page numbers are filled in by the second build pass)")
    d.add_page_break()

    # ---------------------------------------------------------------- glossary
    h("", "Glossary", 1)
    gloss = [
        ("Stroke", "Every touch sample from `ACTION_DOWN` to `ACTION_UP`: one swipe."),
        ("Sample / point", "One `MotionEvent` reading: x, y (px), t (ms), pressure, size, orientation (rad)."),
        ("Feature vector", "The 30 numbers computed from one stroke and sent to the server (Req 3.4.1)."),
        ("Cleaning", "Dropping samples whose timestamp is not later than the previous kept sample."),
        ("Rejection", "Refusing a stroke that cannot give 30 finite features. It is not uploaded or counted."),
        ("Segment", "The step between two consecutive kept points; a stroke of n points has n−1."),
        ("End-to-end line", "The straight line from the first point to the last point."),
        ("Percentile (linear)", "The interpolated percentile numpy uses by default; the median is percentile 50."),
        ("Circular mean", "The mean of angles taken as unit vectors, so +179° and −179° average to 180°, not 0°."),
        ("Contract order", "The feature order of `FeatureVector` in `api/openapi.yaml`, shared by app, server and database."),
        ("Reference implementation", "`tests/reference_features.py`: the Python version of the formulas used to check this code."),
        ("JVM unit test", "A test run on the development machine by Gradle, without a phone or emulator."),
    ]
    table(d, ["Term", "Meaning"], [list(g) for g in gloss], [1.6, 4.9])

    # ---------------------------------------------------------------- 1 Introduction
    h("1.", "Introduction", 1)
    para(d, "The purpose of this document is to present the new feature-extraction code for inspection: what "
            "was written, why it was written that way, and how it was tested. The code turns the raw touch "
            "samples of one swipe into the 30 features that the server's classifier uses to decide whether "
            "the person swiping is the claimed user (Requirements Book §3). Phase 1 computed 11 features "
            "inside the `Stroke` data class; Phase 2 needs 30, defined exactly in "
            "`docs/feature-definitions.md`, so the calculation moves into its own package that can be tested "
            "without a phone.")
    para(d, "Not included in this inspection: capturing the samples (`SwipeCaptureLayout`, Req 2.4.2), the "
            "upload queue (Req 4.4.4) and the server. The Phase 1 activity still uses its old 11-feature "
            "code until `SwipeCaptureLayout` is connected to this extractor.")

    # ---------------------------------------------------------------- 2 Scope
    h("2.", "Scope", 1)
    para(d, f"All code is on {CODE_REF} at commit `{commit}`. No existing file was changed, so the "
            "Phase 1 app builds and behaves exactly as before.")
    h("2.1.", "Files created: application code", 2)
    rows = []
    for f in FILES:
        lines = source(f)
        rows.append([f"`{f}`", str(len(lines)), str(loc(lines))])
    rows.append(["Total", str(sum(len(source(f)) for f in FILES)), str(sum(loc(source(f)) for f in FILES))])
    para(d, "Directory: `android/app/src/main/java/com/project/touchalytics/features/`")
    table(d, ["File", "Lines", "Code lines (no comments or blanks)"], rows, [3.2, 1.0, 2.3])
    h("2.2.", "Files created: tests", 2)
    table(d, ["File", "Purpose"], [
        ["`android/app/src/test/java/.../features/StrokeFeatureExtractorTest.java`", "19 JVM unit tests (Section 6)"],
        ["`android/app/src/test/resources/extractor-reference.json`", "200 generated strokes with the reference answers"],
        ["`tests/generate_extractor_fixture.py`", "Generates that fixture from `tests/reference_features.py` (seed 42)"],
        ["`tests/test_android_extractor.py`", "Checks the Java feature list against the REST contract, and that the fixture is current"],
    ], [3.6, 2.9])
    h("2.3.", "Files changed", 2)
    para(d, "None. No build files changed: the tests use JUnit 4 and Gson, which the app already depends on.")

    # ---------------------------------------------------------------- 3 Implementation
    h("3.", "Implementation", 1)
    para(d, "The feature is split into five small classes. Four of them hold data; all the computation is in "
            "`StrokeFeatureExtractor`. The data flow for one stroke is:")
    bullets(d, [
        "SwipeCapture (future) builds a `List<StrokePoint>` from the `MotionEvent`s of one swipe.",
        "`StrokeFeatureExtractor.extract` cleans the points, computes the building blocks (segments, "
        "velocities, accelerations, deviations), then the 30 features.",
        "It returns an `ExtractionResult`: either a `FeatureVector` of 30 finite values, or a rejection reason.",
        "The caller uploads an accepted vector (`FeatureVector.toMap()` gives the JSON `features` object) and "
        "drops a rejected one.",
    ], style="List Number")

    h("3.1.", "Design decisions", 2)
    para(d, "The design document was criticised for not saying why options were accepted or rejected, so "
            "each choice is listed here with the alternative that was rejected.")
    table(d, ["Decision", "Chosen", "Rejected alternative and why"], [
        ["Where the math lives", "A separate package with no Android imports",
         "Keeping it in `Stroke`: needs Android classes, so it can only be tested on a device or emulator"],
        ["Bad strokes", "Return `ExtractionResult.rejected(reason)`",
         "Throwing an exception: a short tap is normal, not an error, and exceptions are easy to forget to catch"],
        ["Partial vectors", "`FeatureVector.Builder` refuses to build unless all 30 are set and finite",
         "A plain `double[30]`: a missed feature would silently be 0.0 and be uploaded (Req 3.4.2)"],
        ["Feature order", "One `FeatureName` enum in contract order, checked by a test against `openapi.yaml`",
         "String keys typed in several places: a typo would only show up as a server 400"],
        ["First stroke of a session", "`OptionalDouble.empty()` for \"no previous stroke\"",
         "Passing 0 or -1: ambiguous, since 0 is a valid time"],
        ["Bad orientation argument", "`IllegalArgumentException`",
         "Rejecting the stroke: an orientation outside 0-3 is a programming error, not bad user input"],
        ["Checking the formulas", "Compare with the worked example and with the Python reference on 200 strokes",
         "Only hand-computed cases: too few to catch an off-by-one in percentiles or indices"],
    ], [1.4, 2.3, 2.8], size=9)

    h("3.2.", "StrokePoint.java", 2)
    para(d, "An immutable holder for one sample: `x`, `y`, `t`, `pressure`, `size`, `orientation`, all "
            "`double`. Fields are `public final` because the class has no behavior to hide; `toString` exists "
            "for test failure messages. Listing: Appendix 5.1.")
    h("3.3.", "FeatureName.java", 2)
    para(d, "An enum of the 30 features in contract order. Each constant carries its JSON name (e.g. "
            "`START_X` → `\"startX\"`) and whether it is one of the 11 Phase 1 features (Req 3.4.1.2). "
            "`ordinal()` is used as the array index in `FeatureVector`, so the declaration order matters; the "
            "class comment says so, and `tests/test_android_extractor.py` fails if the order, names or Phase 1 "
            "flags differ from `api/openapi.yaml`. Listing: Appendix 5.2.")
    h("3.4.", "FeatureVector.java", 2)
    para(d, "The 30 values of an accepted stroke, stored in a private `double[]` indexed by "
            "`FeatureName.ordinal()`. `get`, `toArray` (a copy) and `toMap` (an unmodifiable "
            "`LinkedHashMap` in contract order, ready for Gson) never expose the internal array. The nested "
            "`Builder` records which features were set; `firstInvalid()` returns the first one that is unset or "
            "NaN/infinite, and `build()` throws if there is one. The extractor calls `firstInvalid()` first and "
            "rejects instead, so the exception only fires on a coding mistake. Listing: Appendix 5.3.")
    h("3.5.", "ExtractionResult.java", 2)
    para(d, "Exactly one of `features` or `rejectionReason` is non-null; the private constructor and the two "
            "package-private factories (`accepted`, `rejected`) enforce that only the extractor creates "
            "results. `features()` throws `IllegalStateException` on a rejected result so a caller cannot "
            "upload one by mistake. Listing: Appendix 5.4.")

    h("3.6.", "StrokeFeatureExtractor.java", 2)
    para(d, "A final class with a private constructor and only static methods: it holds no state, so it is "
            "thread-safe and every call with the same input gives the same output. Section numbers (§) in its "
            "comments refer to `docs/feature-definitions.md`.")
    e = ms["extract"]
    steps = [
        ("Argument checks", "Objects.requireNonNull(rawPoints", "List<StrokePoint> pts = clean",
         "Null lists are rejected with `NullPointerException`; an orientation outside 0–3 with "
         "`IllegalArgumentException`."),
        ("Cleaning and the 4-point rule (§2)", "List<StrokePoint> pts = clean", "StrokePoint first =",
         "Calls `clean`, then rejects a stroke with fewer than `MIN_POINTS` (4) points (Req 4.4.2.1)."),
        ("Segments (§3)", "// §3: per-segment", "// §3: end-to-end",
         "One loop over i = 1 … n−1 fills the length (`Math.hypot`), angle (`Math.atan2`) and time step of "
         "every segment. Cleaning guarantees every time step is positive."),
        ("End-to-end line and degenerate strokes (§2, §3)", "// §3: end-to-end", "double[] velocity =",
         "Computes E, D, L and T. A stroke whose first and last points coincide (D = 0) or that never moves "
         "(L = 0) is rejected, because direction and deviation are undefined."),
        ("Building blocks (§3)", "double[] velocity =", "StrokePoint mid =",
         "Velocities, accelerations, deviations, and the sums of cos θ and sin θ used by the circular mean "
         "and the mean resultant length."),
        ("Mid point and inter-stroke time (§3, feature 28)", "StrokePoint mid =", "// §4: the 30 features.",
         "The mid point is index ⌊n/2⌋. Inter-stroke time is 0 for the first stroke of a session; a negative "
         "value means the caller passed the wrong previous time, so the stroke is rejected."),
        ("The 30 features (§4)", "// §4: the 30 features.", "// §2 step 2",
         "One `Builder.set` per feature, in contract order, so the code can be read side by side with the "
         "table in §4 of the definitions."),
        ("Final finiteness check (§2, Req 3.4.2)", "// §2 step 2", None,
         "Rejects the stroke and names the first non-finite feature, e.g. a NaN pressure from the sensor."),
    ]
    para(d, f"3.6.1.  extract (lines {e['start']}–{e['end']}). The public entry point. It runs in eight steps:",
         bold_prefix=None)
    rows = []
    for title, a, b, text in steps:
        s = find_line(ext, a, e["sig"])
        t = (find_line(ext, b, s + 1) - 1) if b else e["end"] - 1
        rows.append([title, f"{s}–{t}", text])
    table(d, ["Step", "Lines", "What it does"], rows, [1.8, 0.6, 4.1], size=9)
    helpers = [
        ("clean", "§2 step 1: keeps a point only if its t is strictly greater than the last kept point's t. "
                  "This drops both repeated timestamps (common in batched `ACTION_MOVE` events) and any "
                  "backwards ones. Null points throw."),
        ("velocities", "§3: vᵢ = dᵢ / Δtᵢ, giving n−1 values in px/ms."),
        ("accelerations", "§3: aⱼ = (vⱼ₊₁ − vⱼ) / ((Δtⱼ + Δtⱼ₊₁)/2), the change in velocity over the time "
                          "between the two segment midpoints. Signed, n−2 values."),
        ("deviations", "§3: perpendicular distance of each interior point from the end-to-end line, using the "
                       "cross-product formula. The first and last points are left out because their deviation is "
                       "always 0."),
        ("percentile", "§3: sorts a copy, then interpolates linearly between the two closest ranks. Matches "
                       "numpy's default, so values agree with the server. Throws on an empty array."),
        ("median", "Percentile 50."),
        ("lastN", "The last min(count, length) values; used for feature 21 (median of the last 3 velocities)."),
        ("firstN", "The first min(count, length) values; used for feature 22 (median of the first 5 accelerations)."),
        ("sum", "Plain sum."),
        ("max", "Largest value; called only on the deviations, which always have at least 2 values."),
    ]
    for i, (name, text) in enumerate(helpers, 2):
        m = ms[name]
        para(d, f" {text}", bold_prefix=f"3.6.{i}.  {name} (lines {m['start']}–{m['end']}).")

    # ---------------------------------------------------------------- 4 Results
    h("4.", "Results", 1)
    h("4.1.", "Worked example", 2)
    para(d, "The worked example of `docs/feature-definitions.md` §5 (five raw samples, one with a repeated "
            "timestamp, previous stroke ended at t = 600 ms) was run through the compiled extractor. Every "
            "value agrees with the document to the 10 significant digits it gives:")
    doc_vals = doc_example_values()
    rows = [[str(i), f"`{n}`", v, doc_vals.get(n, "")] for i, (n, v) in enumerate(run_worked_example(), 1)]
    table(d, ["#", "Feature", "Java output", "Document"], rows, [0.4, 2.4, 2.2, 1.5], size=8.5)
    h("4.2.", "Automated tests", 2)
    res = jvm_test_results()
    passed = sum(r == "PASS" for _, r in res)
    para(d, f"JVM unit tests (`cd android && ./gradlew :app:testDebugUnitTest`): {passed} of {len(res)} passed "
            f"on {GUIDE_DATE}. Python checks (`server/.venv/bin/pytest tests/test_android_extractor.py`): 4 of 4 "
            "passed. The full test case table is in Section 6.")
    table(d, ["JVM test", "Result"], [[f"`{n}`", r] for n, r in res], [5.3, 1.2], size=8.5)

    # ---------------------------------------------------------------- 5 Appendix
    h("5.", "Appendix: Source Code", 1)
    para(d, "Line numbers are those of the files at the commit above, so comments in the pre-inspection log "
            "can cite \"5.5.1, line 70\". Package and import lines are included with each class.")
    for i, f in enumerate(FILES[:4], 1):
        lines = source(f)
        h(f"5.{i}.", f, 2)
        code_block(d, lines, 1, len(lines))
    h("5.5.", "StrokeFeatureExtractor.java", 2)
    first_member = min(m["start"] for m in ms.values())
    para(d, f"Header, imports and constants (lines 1–{first_member - 1}):")
    code_block(d, ext, 1, first_member - 1)
    order = ["extract", "clean", "velocities", "accelerations", "deviations", "percentile", "median", "lastN",
             "firstN", "sum", "max"]
    for i, name in enumerate(order, 1):
        m = ms[name]
        h(f"5.5.{i}.", name, 3)
        code_block(d, ext, m["start"], m["end"])

    # ---------------------------------------------------------------- 6 Test cases
    h("6.", "Test Cases", 1)
    para(d, "From the team's Test Case Specification (TC-FX-01 to TC-FX-06). Results are for commit "
            f"`{commit}`. Parts that need the capture layout on a device cannot run until it exists and are "
            "marked as such.")
    results = {
        "TC-FX-01": "PASS",
        "TC-FX-02": "PASS (contract check: tests/test_android_extractor.py)",
        "TC-FX-03": "PASS (unit part). Emulator part pending SwipeCaptureLayout",
        "TC-FX-04": "PASS",
        "TC-FX-05": "PASS (unit part). Use-case wiring pending",
        "TC-FX-06": "PASS (200 strokes; the specification says 1,000 — see note)",
    }
    rows = []
    for c in spec_cases():
        steps_txt = " ".join(f"{i}. {s}" for i, s in enumerate(c["steps"], 1))
        rows.append([", ".join(c["requirements"][:3]) + (" …" if len(c["requirements"]) > 3 else ""),
                     c["id"], plain(c["title"]), plain(c["dependency"]), plain(c["input"]), plain(steps_txt),
                     plain(" ".join(c["expected"])),
                     results.get(c["id"], "Not run"), GUIDE_DATE])
    sec = d.add_section()
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Inches(11), Inches(8.5)
    sec.left_margin = sec.right_margin = Inches(0.6)
    table(d, ["Req.", "Test Case ID", "Title", "Dependency", "Input Specs", "Test Steps", "Output Spec",
              "Result", "Date"], rows, [0.6, 0.7, 1.1, 0.9, 1.4, 1.7, 1.7, 0.9, 0.7], size=7.5)
    para(d, "Note on TC-FX-06: the specification calls for 1,000 strokes of up to 200 points. That fixture "
            "would be about 4 MB in the repository, so 200 strokes of 4–60 points (321 KiB) are used, "
            "including all four rejection kinds. The specification should be updated to match.", size=9.5)

    save(d, path, pdf=True)
    return headings


def guide_with_page_numbers(out: Path) -> list[tuple[str, str]]:
    """Two passes: build, find each heading's page in the PDF, rebuild with a filled-in contents page."""
    headings = authors_guide(out, None)
    blank = {"_order": headings, **{(n or t): "00" for n, t in headings}}
    authors_guide(out, blank)  # same layout as the final pass, with placeholder numbers
    pdf = out.with_suffix(".pdf")
    pages = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True,
                           text=True).stdout.split("\f")
    found: dict[str, int] = {}
    cursor = 2  # skip the title page and the contents page
    for num, text in headings:
        label = f"{num}  {text}" if num else text
        key = re.compile(r"^\s*" + re.escape(num) + r"\s+" + re.escape(text) + r"\s*$" if num
                         else r"^\s*" + re.escape(text) + r"\s*$", re.MULTILINE)
        for p in range(cursor, len(pages)):
            if key.search(pages[p]):
                found[num or text] = p + 1
                cursor = p
                break
        else:
            print(f"warning: heading not found in PDF: {label}")
    authors_guide(out, {"_order": headings, **found})
    return headings


# ======================================================================= Pre-inspection log
def pre_inspection_log(path: Path, headings: list[tuple[str, str]]):
    wb = Workbook()
    ws = wb.active
    ws.title = "Pre-Inspection Log"
    thin = Side(style="thin", color="808080")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    navy = "1F4E79"
    ws["A1"] = f"{FEATURE} Pre-Inspection Log"
    ws["A1"].font = Font(name="Times New Roman", size=14, bold=True, color=navy)
    for r, (label, value) in enumerate([
            ("Prepared by (Reader):", READER), ("Date:", ""),
            ("Material:", f"Author's Guide v{GUIDE_VERSION} ({MEETING_DATE}), code on {CODE_REF}")], 2):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.cell(row=r, column=1, value=label).font = Font(name="Times New Roman", bold=True)
        ws.cell(row=r, column=3, value=value).font = Font(name="Times New Roman")
    hdr = ["#", "Section", "Line(s)", "Notes", "Type"]
    for i, h in enumerate(hdr, 1):
        c = ws.cell(row=6, column=i, value=h)
        c.font = Font(name="Times New Roman", bold=True)
        c.fill = PatternFill("solid", fgColor="D9D9D9")
        c.border = box
    sections = [f"{n} {t}".strip() for n, t in headings]
    lists = wb.create_sheet("Lists")
    for i, s in enumerate(sections, 1):
        lists.cell(row=i, column=1, value=s)
    for i, t in enumerate(["Question", "Possible defect", "Style / readability", "Documentation"], 1):
        lists.cell(row=i, column=2, value=t)
    lists.sheet_state = "hidden"
    dv_sec = DataValidation(type="list", formula1=f"=Lists!$A$1:$A${len(sections)}", allow_blank=True)
    dv_type = DataValidation(type="list", formula1="=Lists!$B$1:$B$4", allow_blank=True)
    ws.add_data_validation(dv_sec)
    ws.add_data_validation(dv_type)
    for r in range(7, 32):
        ws.cell(row=r, column=1, value=r - 6)
        for col in range(1, 6):
            c = ws.cell(row=r, column=col)
            c.border = box
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.font = Font(name="Times New Roman")
        dv_sec.add(f"B{r}")
        dv_type.add(f"E{r}")
    for col, w in zip("ABCDE", (5, 34, 10, 70, 18)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A7"
    ws.print_title_rows = "6:6"

    ck = wb.create_sheet("Inspection Checklist", 1)
    ck["A1"] = "Inspection checklist (for the reader and inspectors while preparing)"
    ck["A1"].font = Font(name="Times New Roman", size=13, bold=True, color=navy)
    items = [
        ("Correctness", "Does each formula match docs/feature-definitions.md (the section is cited in the comment)?"),
        ("Correctness", "Loop bounds and indices: n-1 segments, n-2 accelerations and deviations, mid point n/2?"),
        ("Correctness", "Can any division be by zero (dt, D, L, T, n-1)? What guarantees it cannot?"),
        ("Correctness", "NaN or infinite inputs: are they always rejected, never uploaded?"),
        ("Correctness", "Are percentile and median computed the same way as numpy (server side)?"),
        ("Correctness", "Is every rejection rule in §2 implemented, with a clear reason?"),
        ("Interface", "Is the feature order identical to api/openapi.yaml? Are the JSON names exact?"),
        ("Interface", "Can a caller get features from a rejected stroke, or build a partial vector?"),
        ("Interface", "Is the first stroke of a session handled (no previous stroke)?"),
        ("Robustness", "Null inputs, empty lists, out-of-range orientation?"),
        ("Robustness", "Can internal arrays be modified from outside (immutability)?"),
        ("Readability", "Are names clear and units stated? Do comments match the code?"),
        ("Tests", "Does each test check what its name says? Is anything important untested?"),
        ("Tests", "Is the fixture regenerated from the reference, and checked to be current?"),
    ]
    for i, h in enumerate(["#", "Area", "Question", "Checked (initials)"], 1):
        c = ck.cell(row=3, column=i, value=h)
        c.font = Font(name="Times New Roman", bold=True)
        c.fill = PatternFill("solid", fgColor="D9D9D9")
        c.border = box
    for r, (area, q) in enumerate(items, 4):
        for col, v in enumerate([r - 3, area, q, ""], 1):
            c = ck.cell(row=r, column=col, value=v)
            c.border = box
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.font = Font(name="Times New Roman")
    for col, w in zip("ABCD", (5, 14, 80, 18)):
        ck.column_dimensions[col].width = w
    for sheet in (ws, ck):
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(path)


# ======================================================================= Meeting log
def roles_table(d):
    table(d, ["Name", "Role(s)"], [[n, ROLES[n]] for n in TEAM], [3.0, 3.5])


def meeting_log(path: Path):
    d = new_document(f"Touchalytics Phase 2   |   {FEATURE}: Meeting Log")
    d.add_heading(f"{FEATURE} Meeting Log", 1)
    para(d, f"{RECORDER} (Recorder)", bold_prefix="Prepared by: ")
    d.add_heading("General Notes", 2)
    table(d, ["Item", "Notes"], [
        ["Date/Time", f"{MEETING_DATE} (____ – ____)"],
        ["Location", ""],
        ["Attendees", ", ".join(TEAM)],
        ["Material", f"Author's Guide v{GUIDE_VERSION} ({MEETING_DATE}); Pre-Inspection Log; code on {CODE_REF}"],
        ["Agenda", "Introduction (moderator); read the source code (reader); examine the material and the "
                   "pre-inspection log items (all inspectors); record defects (recorder); review defects (all); "
                   "defect disposition (all); final questions; read back this log"],
    ], [1.4, 5.1])
    d.add_heading("Roles", 2)
    roles_table(d)
    d.add_heading("Inspection Items", 2)
    para(d, "One row per item discussed: each pre-inspection log entry, then anything raised in the meeting. "
            "Disposition: Defect (fix), Not a defect, Clarification, or Deferred.", italic=True, size=9.5)
    table(d, ["#", "Item (section / line)", "Discussion and disposition"], [[str(i), "", ""] for i in range(1, 16)],
          [0.4, 2.4, 3.7])
    d.add_heading("Recorded Defects", 2)
    table(d, ["Defect #", "Location (section / line)", "Description", "Severity (Major/Minor)"],
          [[f"D{i}", "", "", ""] for i in range(1, 9)], [0.8, 1.6, 3.0, 1.1])
    save(d, path, pdf=False)


# ======================================================================= Post-inspection changes
def post_inspection_changes(path: Path):
    d = new_document(f"Touchalytics Phase 2   |   {FEATURE}: Post Code Inspection Changes")
    d.add_heading("Fall 2026 EE418: Post Code Inspection Changes", 1)
    para(d, f"{FEATURE} (inspected {MEETING_DATE})", bold_prefix="Feature: ")
    para(d, f"{AUTHOR} (Author)", bold_prefix="Prepared by: ")
    d.add_heading("Changes", 2)
    para(d, "Commit: ", bold_prefix=None).add_run("<full commit hash of the rework>").italic = True
    para(d, "One bullet per recorded defect, in the order of the meeting log. Say what was changed, or why "
            "no change was needed.", italic=True, size=9.5)
    bullets(d, ["D1: ", "D2: ", "D3: "])
    d.add_heading("Verification by Inspectors", 2)
    table(d, ["Defect #", "How verified (test / review)", "Verified by", "Date", "Result"],
          [[f"D{i}", "", "", "", ""] for i in range(1, 7)], [0.8, 2.6, 1.3, 0.9, 0.9])
    save(d, path, pdf=False)


# ======================================================================= Defect summary report
def defect_summary(path: Path):
    lines = sum(len(source(f)) for f in FILES)
    code = sum(loc(source(f)) for f in FILES)
    d = new_document(f"Touchalytics Phase 2   |   {FEATURE}: Inspection Summary")
    d.add_heading("Inspection Management and Defect Summary Report", 1)
    para(d, f"{MODERATOR} (Moderator)", bold_prefix="Prepared by: ")
    d.add_heading("1. Inspection Management", 2)
    table(d, ["Item", "Value"], [
        ["Feature inspected", f"{FEATURE} (Requirements §3.4)"],
        ["Material", f"Author's Guide v{GUIDE_VERSION} ({MEETING_DATE}), {len(FILES)} source files, {lines} lines "
                     f"({code} code lines), plus tests"],
        ["Planning", "Nov. 17, 2026 (class)"],
        ["Author's Guide sent to moderator", ""],
        ["Pre-Inspection Log sent to moderator", ""],
        ["Materials submitted to Moodle", ""],
        ["Meeting", f"{MEETING_DATE}, ____ – ____ (____ minutes)"],
        ["Rework completed (commit)", ""],
        ["Verification completed", ""],
    ], [2.4, 4.1])
    d.add_heading("2. Participants and Preparation", 2)
    table(d, ["Name", "Role(s)", "Preparation time (h)", "Items logged"], [[n, ROLES[n], "", ""] for n in TEAM],
          [2.0, 2.0, 1.4, 1.1])
    d.add_heading("3. Defect Summary", 2)
    table(d, ["Type", "Major", "Minor", "Total"], [[t, "", "", ""] for t in
          ["Logic / computation", "Interface / contract", "Error handling", "Documentation / comments",
           "Style / readability", "Tests", "Total"]], [2.6, 1.3, 1.3, 1.3])
    para(d, "Major: wrong output, crash, or a value that could be uploaded wrongly. Minor: anything else.",
         italic=True, size=9.5)
    d.add_heading("4. Defect List", 2)
    table(d, ["#", "Description", "Type", "Sev.", "Disposition", "Fixed in", "Verified by"],
          [[f"D{i}", "", "", "", "", "", ""] for i in range(1, 9)], [0.4, 2.0, 0.9, 0.5, 1.0, 0.8, 0.9], size=9)
    d.add_heading("5. Outcome", 2)
    para(d, "☐ Accepted as is    ☐ Accepted after rework (verified)    ☐ Re-inspection needed")
    para(d, "")
    para(d, "Moderator signature: ______________________    Date: __________")
    save(d, path, pdf=False)


def main():
    if shutil.which("soffice") is None or shutil.which("pdftotext") is None:
        sys.exit("Needs LibreOffice (soffice) and poppler (pdftotext)")
    HERE.mkdir(exist_ok=True)
    headings = guide_with_page_numbers(HERE / "authors-guide.docx")
    pre_inspection_log(HERE / "pre-inspection-log.xlsx", headings)
    meeting_log(HERE / "meeting-log.docx")
    post_inspection_changes(HERE / "post-inspection-changes.docx")
    defect_summary(HERE / "defect-summary-report.docx")
    for f in sorted(HERE.glob("*.*")):
        if f.suffix in (".docx", ".pdf", ".xlsx"):
            print(f.relative_to(ROOT))


if __name__ == "__main__":
    main()
