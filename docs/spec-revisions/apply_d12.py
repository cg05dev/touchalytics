"""Apply decision D12 (one Isolation Forest per user) to the requirements book and the SDD.

The two specification PDFs have no editable source in the repository (they were printed from a
browser), so this script edits them in place: it removes the old wording of each affected
passage and sets the new wording in the same position, font (Liberation Serif), size, line
spacing and alignment. Everything else on every page is untouched. New text is underlined in
blue so a reader can tell it from the Rev 2 marks (red struck-through, green underlined).

It always starts from the Rev 2 PDFs in git history, so it can be re-run:

    server/.venv/bin/python docs/spec-revisions/apply_d12.py

Outputs: docs/requirements-book-rev3-marked.pdf and docs/software-design-document.pdf.
Needs PyMuPDF (requirements-dev.txt) and the Liberation fonts in /usr/share/fonts/truetype.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
BASE_COMMIT = "27aa08e"  # "Add README and Phase 2 spec documents": the Rev 2 PDFs
REQ_IN, REQ_OUT = "docs/requirements-book-rev2-marked.pdf", ROOT / "docs/requirements-book-rev3-marked.pdf"
SDD_IN, SDD_OUT = "docs/software-design-document.pdf", ROOT / "docs/software-design-document.pdf"
FONT_DIR = Path("/usr/share/fonts/truetype")

BLUE = "#1a5fb4"
CSS = f"""
@font-face {{font-family: LS; src: url(LiberationSerif-Regular.ttf);}}
@font-face {{font-family: LS; src: url(LiberationSerif-Bold.ttf); font-weight: bold;}}
@font-face {{font-family: LS; src: url(LiberationSerif-Italic.ttf); font-style: italic;}}
@font-face {{font-family: LM; src: url(LiberationMono-Regular.ttf);}}
body {{font-family: LS; color: #111111; margin: 0;}}
p {{margin: 0;}}
code {{font-family: LM; font-size: 8.6pt;}}
ins {{color: {BLUE}; text-decoration: underline;}}
del {{color: #b00020; text-decoration: line-through;}}
.added {{color: #11632a; text-decoration: underline;}}
"""
ARCHIVE = pymupdf.Archive(str(FONT_DIR))


def _from_git(path: str) -> pymupdf.Document:
    data = subprocess.run(["git", "show", f"{BASE_COMMIT}:{path}"], cwd=ROOT, check=True,
                          capture_output=True).stdout
    return pymupdf.open(stream=data, filetype="pdf")


# ---------------------------------------------------------------- measuring the original

@dataclass
class Line:
    text: str
    bbox: pymupdf.Rect
    baseline: float
    size: float
    chars: list  # (x0, char)


def lines_of(page: pymupdf.Page) -> list[Line]:
    out = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            chars = [(c["bbox"][0], c["c"]) for s in spans for c in s["chars"]]
            out.append(Line("".join(c for _, c in chars), pymupdf.Rect(line["bbox"]),
                            spans[0]["origin"][1], spans[0]["size"], chars))
    return sorted(out, key=lambda l: (round(l.baseline, 1), l.bbox.x0))


_offsets: dict[tuple, float] = {}


def baseline_offset(size: float, pitch: float) -> float:
    """Distance from an HTML box's top to its first baseline, measured once on a scratch page."""
    key = (round(size, 2), round(pitch, 2))
    if key not in _offsets:
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_htmlbox(pymupdf.Rect(50, 100, 500, 200), "<p>Hg</p>", archive=ARCHIVE,
                            css=CSS + f"body {{font-size: {size}pt; line-height: {pitch}pt;}}")
        _offsets[key] = lines_of(page)[0].baseline - 100
    return _offsets[key]


# ---------------------------------------------------------------- one replacement

@dataclass
class Edit:
    page: int                  # 1-based
    start: str                 # text the first old line starts with (after stripping)
    html: str                  # new content, inner HTML of one paragraph
    lines: int = 1             # old lines to replace
    max_lines: Optional[int] = None  # lines the new text may use (default: same as old)
    keep: Optional[str] = None       # prefix of the first line to keep (a requirement number)
    right: Optional[float] = None    # right edge of the text column
    x_min: float = 0                 # only match lines starting at or right of this x
    align: str = "left"
    size: Optional[float] = None
    pitch: Optional[float] = None
    mark: bool = True                # wrap the new text in <ins>


def apply(doc: pymupdf.Document, edit: Edit) -> None:
    page = doc[edit.page - 1]
    all_lines = lines_of(page)
    first_i = next((i for i, l in enumerate(all_lines)
                    if l.text.strip().startswith(edit.start) and l.bbox.x0 >= edit.x_min - 0.5), None)
    if first_i is None:
        raise SystemExit(f"p{edit.page}: no line starts with {edit.start!r}")
    first = all_lines[first_i]
    # The following lines of the same column (same left edge, or the hanging indent of a list item).
    group = [first]
    for l in all_lines[first_i + 1:]:
        if len(group) == edit.lines:
            break
        if l.baseline > group[-1].baseline + 0.5 and abs(l.bbox.x0 - first.bbox.x0) < 12 \
                and (edit.right is None or l.bbox.x0 < edit.right):
            group.append(l)
    if len(group) != edit.lines:
        raise SystemExit(f"p{edit.page}: found {len(group)} of {edit.lines} lines after {edit.start!r}")

    size = edit.size or first.size
    pitch = edit.pitch or (group[1].baseline - group[0].baseline if len(group) > 1 else size * 1.32)
    right = edit.right or max(l.bbox.x1 for l in group) + 0.5

    # Where the new text starts on the first line: after the kept prefix, at its first visible char.
    x_cut = first.bbox.x0
    if edit.keep:
        if not first.text.startswith(edit.keep):
            raise SystemExit(f"p{edit.page}: {first.text[:30]!r} does not start with {edit.keep!r}")
        rest = first.chars[len(edit.keep):]
        x_cut = next(x for x, c in rest if not c.isspace() and c != "\xa0")
    left = min([x_cut] + [l.bbox.x0 for l in group[1:]])

    for i, l in enumerate(group):
        x0 = x_cut - 0.3 if i == 0 else l.bbox.x0 - 0.5
        page.add_redact_annot(pymupdf.Rect(x0, l.bbox.y0 + 1, right + 1, l.bbox.y1 - 1), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)

    max_lines = edit.max_lines or edit.lines
    top = first.baseline - baseline_offset(size, pitch)
    rect = pymupdf.Rect(left, top, right, top + max_lines * pitch + 0.5)
    body = f"<ins>{edit.html}</ins>" if edit.mark else edit.html
    html = f'<p style="text-indent: {x_cut - left:.2f}pt">{body}</p>'
    css = CSS + f"body {{font-size: {size}pt; line-height: {pitch}pt; text-align: {edit.align};}}"
    spare, scale = page.insert_htmlbox(rect, html, css=css, archive=ARCHIVE, scale_low=1)
    if spare < 0:
        raise SystemExit(f"p{edit.page}: new text for {edit.start!r} needs more than {max_lines} line(s)")


def html_box(page: pymupdf.Page, rect: pymupdf.Rect, html: str, size: float, pitch: float) -> float:
    """Insert HTML at the top of `rect`; returns the y where the text ends."""
    css = CSS + f"body {{font-size: {size}pt; line-height: {pitch}pt;}}"
    spare, _ = page.insert_htmlbox(rect, html, css=css, archive=ARCHIVE, scale_low=1)
    if spare < 0:
        raise SystemExit(f"text does not fit in {rect}")
    return rect.y1 - spare


def dot(page: pymupdf.Page, x: float, baseline: float) -> None:
    """A list bullet like the originals: a 3 pt dark dot at x-height."""
    page.draw_circle(pymupdf.Point(x + 1.5, baseline - 3.0), 1.5, color=None, fill=(0.067, 0.067, 0.067))


# ---------------------------------------------------------------- requirements book -> Rev 3

REQ_RIGHT = 560.2  # right edge of the requirements book's text column

REQ_EDITS = [
    Edit(12, right=REQ_RIGHT, start="6.3.2.", keep="6.3.2.\xa0 Match:", html="The claimed user’s model accepts the stroke as that user’s."),
    Edit(13, right=REQ_RIGHT, start="/authenticate/12. The service", lines=2, align="justify", mark=False,
         html="/authenticate/12. The service <ins>scores the stroke with user 12’s model</ins> and returns "
              "{&quot;match&quot;: true} or {&quot;match&quot;: false}. If the vector omits phone "
              "orientation, the service returns 400 and names that field. The database is unchanged."),
    Edit(14, right=REQ_RIGHT, start="7.2.1.", keep="7.2.1.", lines=2, align="justify",
         html="Assume one model per enrolled user is acceptable: each user’s model decides whether a "
              "stroke is that user’s, so a single enrolled user can be verified."),
    Edit(14, right=REQ_RIGHT, start="7.3.2.", keep="7.3.2.\xa0 False accept:",
         html="A stroke from someone other than the claimed user is accepted by the claimed user’s model."),
    Edit(14, right=REQ_RIGHT, start="7.3.3.", keep="7.3.3.\xa0 False reject:",
         html="A stroke from the claimed user is rejected by that user’s model."),
    Edit(14, right=REQ_RIGHT, start="7.4.4.", keep="7.4.4.",
         html="The trainer shall fit one model per remaining user and shall save the models with a "
              "version ID."),
    Edit(15, right=REQ_RIGHT, start="7.4.6.1.", keep="7.4.6.1.", lines=2, align="justify",
         html="If the claimed user has no model in the current version, the service shall retrain once "
              "from MySQL and then classify."),
]


def revise_cover(doc: pymupdf.Document) -> None:
    """Replace the Rev 2 box with one listing Rev 3 above the Rev 2 entry."""
    page = doc[0]
    box = next(d["rect"] for d in page.get_drawings()
               if d.get("color") and d["rect"].width > 300 and d["rect"].y0 > 400)
    page.add_redact_annot(box + (-1, -1, 1, 1), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)

    size, pitch = 9.79, 13.6
    rev3 = (
        '<p style="color:#1f4e79"><b>Revision 3 &#xb7; November 26, 2026</b></p>'
        '<p style="margin-top:4pt">Changes from Revision 2 are marked in place with '
        '<ins>underlined blue text</ins>. They record team decision D12 (docs/decisions.md): '
        'authentication uses one model per enrolled user instead of a multi-class classifier. '
        'Requirement numbers are unchanged.</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Changed:</b> 6.3.2 (match), the 6.5 example, '
        '7.2.1, 7.3.2, 7.3.3, 7.4.4, and 7.4.6.1.</p>'
    )
    rev2 = (
        '<p style="color:#1f4e79; margin-top:9pt"><b>Revision 2 &#xb7; October 27, 2026</b></p>'
        '<p style="margin-top:4pt">Changes from Revision 1 are marked in place: '
        '<del>struck-through red text</del> has been removed, and <span class="added">underlined '
        'green text</span> has been added.</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Removed:</b> testing and verification '
        'content, per instructor feedback (1.1, 3.4.3, 3.5, 6.2.3, 8.2.4, and Section 9).</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Added:</b> finger orientation per touch '
        'point and phone orientation per stroke (2.4.2.1, 4.3.3, 4.4.2, 4.4.2.2), which features '
        '3.4.1.3.7, 3.4.1.3.29, and 3.4.1.3.30 require.</p>'
    )
    inner = pymupdf.Rect(box.x0 + 12.7, box.y0 + 8, box.x1 - 12, box.y0 + 300)
    text_end = html_box(page, inner, rev3 + rev2, size, pitch)

    # Grow the border to the text (same padding as the original), and draw the bullets.
    page.draw_rect(pymupdf.Rect(box.x0, box.y0, box.x1, text_end + 9), color=(0.6, 0.6, 0.6), width=0.75)
    for l in lines_of(page):
        if not inner.y0 <= l.bbox.y0 <= text_end:
            continue
        if l.text.startswith(("Changed:", "Removed:", "Added:")):
            dot(page, inner.x0 + 2.7, l.baseline)


# ---------------------------------------------------------------- SDD -> Revision 2

COL = {"option": (102.2, 185.1), "pros": (194.2, 339.5), "cons": (349.3, 467.1), "verdict": (476.5, 554.1)}


def cell(page, start, column, html, lines=1, max_lines=None):
    x_min, right = COL[column]
    return Edit(page, start, html, lines=lines, max_lines=max_lines, x_min=x_min, right=right,
                size=8.8, pitch=10.5)


SDD_EDITS = [
    Edit(1, "EE418 Software", mark=False, right=559.0,
         html="EE418 Software Engineering Senior Design &#xb7; Christian Garrelts, Marqus McIntosh, "
              "Brendan Kelley &#xb7; <ins>Revision 2 (11.5)</ins>"),
    Edit(2, "Closed-set classifier.", lines=2, right=559.0,
         html="<b>Fixed false-reject rate.</b> Each user’s model treats about 10% of that user’s own "
              "strokes as outliers, so some genuine swipes are rejected; the K-of-N lock absorbs "
              "isolated rejects (D12)."),
    Edit(7, "only match, never", right=559.0,
         html="only <code>match</code> and the model version, and logs an <code>auth_events</code> row."),
    Edit(7, "The trainer fits a scaled", lines=2, right=559.0,
         html="The trainer fits one scaled Isolation Forest per enrolled user on 30-feature MySQL "
              "samples, scores them and the Phase 1 KNN on the same held-out strokes, and records both "
              "in <code>model_versions</code>; the service serves the current version from memory."),
    Edit(7, "4. Fit", keep="4.", right=559.0,
         html="Fit <code>StandardScaler</code> + <code>IsolationForest</code> for each user on that "
              "user’s training strokes (100 trees, contamination 0.1)."),
    Edit(7, "7. Save the model", keep="7.", lines=2, right=559.0,
         html="Save the model file, then insert its <code>model_versions</code> row. It becomes "
              "<code>current</code> only if it beats the baseline on this split or has one user; "
              "otherwise it stays a <code>candidate</code> (7.4.4, 7.4.7)."),
    Edit(7, "Each held-out stroke", lines=2, right=559.0,
         html="Each held-out stroke is a genuine claim for its own user and an impostor claim against "
              "the model of each of the other U − 1 users. With N test strokes:"),
    Edit(7, "FRR = E / N", right=559.0,
         html="<b>FRR = rejected genuine / N</b>, <b>FAR = accepted impostor / (N × (U − 1))</b>, "
              "<b>accuracy = 1 − (FAR + FRR) / 2</b>"),
    Edit(8, "ModelStore loads", lines=3, right=559.0,
         html="<b>ModelStore</b> loads the current version at startup without training (7.4.7). For a "
              "claimed user missing from the model, it takes a lock, checks again, and runs the trainer "
              "once; that version is always promoted. A user under 50 strokes gets 400 without a "
              "retrain (7.4.6)."),
    cell(8, "RBF SVM with scaling", "option", "RBF SVM or random forest", max_lines=2),
    cell(8, "Training cost grows", "cons", "Closed set: any stroke maps to some enrolled user", lines=2),
    cell(8, "Selected,", "verdict", "Rejected (D12)", lines=2),
    cell(8, "Random forest", "option", "Isolation Forest per user", max_lines=2),
    cell(8, "No scaling; fast", "pros", "Asks “is this the claimed user?”; serves a single enrolled user",
         max_lines=2),
    cell(8, "Tends to fit session", "cons", "About 10% FRR by design (contamination)", max_lines=2),
    cell(8, "Configurable", "verdict", "<b>Selected</b> (D12)", lines=2),
    cell(8, "Prediction equals the", "option", "Claimed user’s model accepts it", lines=2),
    cell(8, "Matches 6.3.2", "pros", "Matches 6.3.2 (Rev 3)"),
    cell(8, "FAR and FRR move", "cons", "Operating point set by contamination", max_lines=2),
    cell(8, "Probability threshold", "option", "Prediction = claimed"),
    cell(8, "Tunable operating point", "pros", "Phase 1 rule"),
    cell(8, "Changes the match", "cons", "Needs a multi-class model"),
    cell(8, "Optional analysis", "verdict", "Rejected (D12)"),
    Edit(8, "Scaling is the key change", right=559.0,
         html="The key change from Phase 1 is one model per user: each stroke is judged only against "
              "the claimed user’s own strokes."),
    Edit(10, "A new version becomes", lines=4, x_min=135.6, right=317.1, size=8.8, pitch=10.9,
         html="A new version becomes <code>current</code> only if it beats the Phase 1 baseline's "
              "accuracy on the same split or was trained on one user; otherwise it is stored as "
              "<code>candidate</code> and the previous model stays live"),
]


def revise_sdd_11_4(doc: pymupdf.Document) -> None:
    """11.4 proposed the orientation change, which Rev 2 already made. Replace it with the
    requirement changes as they now stand, and add 11.5 Revision history."""
    page = doc[9]
    old = [l for l in lines_of(page) if l.bbox.y0 > 375 and l.bbox.y1 < 430]
    for l in old:
        page.add_redact_annot(l.bbox + (-0.5, 1, 0.5, -1), fill=False)
    page.add_redact_annot(pymupdf.Rect(56, 400, 61, 407), fill=False)  # the old bullet dot
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
    heading = old[0]
    html = (
        '<p style="font-size:10.5pt"><b><ins>11.4 Requirement changes</ins></b></p>'
        '<p style="margin-top:4.5pt; margin-left:16pt"><ins><b>Orientation capture (4.4.2).</b> Features 7, 29 and 30 '
        'need finger orientation per point and phone orientation per stroke. Requirements Book '
        'Rev 2 added both.</ins></p>'
        '<p style="margin-top:2pt; margin-left:16pt"><ins><b>One model per user (D12).</b> 6.3.2, 7.2.1, 7.3.2, 7.3.3, '
        '7.4.4 and 7.4.6.1 now describe a per-user model instead of a multi-class classifier; '
        'Requirements Book Rev 3 makes the change.</ins></p>'
        '<p style="font-size:10.5pt; margin-top:9pt"><b><ins>11.5 Revision history</ins></b></p>'
        '<p style="margin-top:4.5pt; margin-left:16pt"><ins><b>Revision 2, November 26, 2026.</b> Sections 2.3, 7.1, '
        '8, 8.1, 8.2, 11.2 and 11.4 changed for the per-user Isolation Forest (docs/decisions.md '
        'D12). Changed text is underlined in blue.</ins></p>'
        '<p style="margin-top:2pt; margin-left:16pt"><ins><b>Revision 1, October 27, 2026.</b> First issue.</ins></p>'
    )
    top = heading.baseline - baseline_offset(10.5, 13.5)
    html_box(page, pymupdf.Rect(heading.bbox.x0, top, 559.0, top + 200), html, 10.0, 12.8)
    for l in lines_of(page):
        if l.bbox.y0 > heading.bbox.y1 and l.text.startswith(("Orientation capture", "One model per",
                                                               "Revision 2,", "Revision 1,")):
            dot(page, 57.0, l.baseline)


# ---------------------------------------------------------------- main

def main() -> int:
    req = _from_git(REQ_IN)
    revise_cover(req)
    for e in REQ_EDITS:
        apply(req, e)
    req.set_metadata({**req.metadata, "title": "Touchalytics Phase 2 Software Requirements Book, Rev 3"})
    req.subset_fonts()
    req.save(REQ_OUT, garbage=3, deflate=True)

    sdd = _from_git(SDD_IN)
    for e in SDD_EDITS:
        apply(sdd, e)
    revise_sdd_11_4(sdd)
    sdd.set_metadata({**sdd.metadata, "title": "Touchalytics Phase 2 Software Design Document, Revision 2"})
    sdd.subset_fonts()
    sdd.save(SDD_OUT, garbage=3, deflate=True)
    print(f"wrote {REQ_OUT.relative_to(ROOT)} and {SDD_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
