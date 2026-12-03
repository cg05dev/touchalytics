"""Apply decisions D14, D15 and D16 to the requirements book (Rev 3 -> Rev 4) and the SDD
(Revision 2 -> Revision 3).

Same method as apply_d12.py, whose functions it reuses: each affected passage is removed and the
new wording set in the same position, font, size and line spacing. Changes in this revision are
purple, so they can be told from Rev 3's blue: underlined text is new, struck-through text is
removed.

    D14  each use case counts at most ceil(50 / U) = 25 of the 50 enrollment strokes
    D15  the image-comparison use case is dropped (Req 2.4.1 relaxed, 2.4.1.1 withdrawn)
    D16  tuned per-user model; promotion decided on unseen strangers (SDD only)

It always starts from the PDFs at BASE_COMMIT, so it can be re-run:

    server/.venv/bin/python docs/spec-revisions/apply_d14_d16.py

Outputs: docs/requirements-book-rev4-marked.pdf and docs/software-design-document.pdf.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_d12 as base  # noqa: E402
from apply_d12 import Edit, apply, baseline_offset, cell, dot, html_box, lines_of  # noqa: E402

ROOT = base.ROOT
BASE_COMMIT = "c6cea21"  # "Revise the requirements book (Rev 3) and the SDD (Revision 2) for D12"
REQ_IN, REQ_OUT = "docs/requirements-book-rev3-marked.pdf", ROOT / "docs/requirements-book-rev4-marked.pdf"
SDD_IN, SDD_OUT = "docs/software-design-document.pdf", ROOT / "docs/software-design-document.pdf"
PURPLE = "#7b1fa2"
base.CSS += f"""
.r {{color: {PURPLE}; text-decoration: underline;}}
.s {{color: {PURPLE}; text-decoration: line-through;}}
"""
R = REQ_RIGHT = base.REQ_RIGHT
SDD_RIGHT = 559.0


def new(html: str) -> str:
    return f'<span class="r">{html}</span>'


def gone(html: str) -> str:
    return f'<span class="s">{html}</span>'


def _from_git(path: str) -> pymupdf.Document:
    data = subprocess.run(["git", "show", f"{BASE_COMMIT}:{path}"], cwd=ROOT, check=True,
                          capture_output=True).stdout
    return pymupdf.open(stream=data, filetype="pdf")


def E(*args, **kw) -> Edit:
    """An edit whose HTML marks its own changes in purple. See revise() for passages already blue."""
    return Edit(*args, mark=False, **kw)


BLUE = 0x1a5fb4  # the previous revision's marking


def _old_lines(page: pymupdf.Page, e: Edit) -> list:
    """The lines apply() will replace (same matching rule)."""
    lines = lines_of(page)
    i = next(i for i, l in enumerate(lines)
             if l.text.strip().startswith(e.start) and l.bbox.x0 >= e.x_min - 0.5)
    group = [lines[i]]
    for l in lines[i + 1:]:
        if len(group) == e.lines:
            break
        if l.baseline > group[-1].baseline + 0.5 and abs(l.bbox.x0 - lines[i].bbox.x0) < 12 \
                and (e.right is None or l.bbox.x0 < e.right):
            group.append(l)
    return group


def revise(doc: pymupdf.Document, e: Edit) -> None:
    """apply(), but old blue underlines are removed so they cannot show under the reflowed text,
    and a passage that was the last revision's blue text stays blue apart from this revision's purple."""
    page = doc[e.page - 1]
    group = _old_lines(page, e)
    right = e.right or max(l.bbox.x1 for l in group)
    area = pymupdf.Rect(group[0].bbox.x0, group[0].bbox.y0, right, group[-1].bbox.y1)
    spans = sorted(((s["origin"][1], s["origin"][0]), s["color"])
                   for b in page.get_text("dict", clip=area)["blocks"] for ln in b.get("lines", [])
                   for s in ln["spans"] if s["text"].strip())
    if any(color == BLUE for _, color in spans):
        for l in group:
            page.add_redact_annot(pymupdf.Rect(l.bbox.x0 - 3, l.baseline + 0.2, right + 3, l.baseline + 3.5),
                                  fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, text=pymupdf.PDF_REDACT_TEXT_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        if spans[0][1] == BLUE:  # the passage was the last revision's text: keep it blue
            e = Edit(**{**e.__dict__, "mark": True})
    apply(doc, e)


# ---------------------------------------------------------------- requirements book -> Rev 4

REQ_EDITS = [
    # D15
    E(2, "one use case, including", lines=2, right=R,
      html=f"one use case, including {gone('an image-comparison task and')} a Fruit Ninja–style swipe "
           "game, through one shared capture interface."),
    E(4, "The application shall offer an image-comparison", lines=3, right=R, align="justify",
      html=f"The application shall offer {gone('an image-comparison gallery and')} a Fruit Ninja–style "
           "swipe game, and shall keep a reading/browsing task so Phase 1-style strokes can still be "
           f"collected. {gone('All three')} {new('Both')} call one SwipeCapture component. Adding a later "
           "use case shall not require a change to feature extraction, upload, or authentication."),
    E(4, "2.3.1.", keep="2.3.1.\xa0 Use case:", right=R,
      html=f"A screen whose purpose gives the user a reason to swipe ({gone('compare images,')} slice "
           "targets, read)."),
    E(4, "2.4.1.", keep="2.4.1.", right=R,
      html=f"The application shall provide at least {gone('two')} {new('one')} swipe use "
           f"case{gone('s')} that {gone('are')} {new('is')} not the Phase 1 news page."),
    E(4, "2.4.1.1.", keep="2.4.1.1.", lines=2, right=R,
      html=gone("The application shall provide an image-comparison use case in which the user swipes "
                "to move between images.") + " " + new("Withdrawn (D15).")),
    E(4, "2.4.4.1.", keep="2.4.4.1.", right=R,
      html=f"The use-case name shall be one of: news, {gone('image-comparison,')} swipe-game, or a later "
           "registered name."),
    E(5, "The user opens the application", lines=4, right=R, align="justify",
      html=f"The user opens the application, enters a user ID (Section 4), and chooses "
           f"{gone('Image Comparison')} {new('News')}. Each swipe is captured by SwipeCapture, tagged "
           f"{gone('image-comparison')} {new('news')}, and sent down the path in Figure 1.2.1. The user "
           "then switches to the swipe game. The next stroke is tagged swipe-game. The stroke count and "
           "the verification window are not cleared. A reviewer can query MySQL for strokes of one use "
           "case and receive only those strokes."),
    E(8, "across rotation, and a status", right=R,
      html=f"across rotation, and a status display that stays readable while the user is playing a game "
           f"or {gone('comparing images')} {new('reading')}."),
    # D14
    E(8, "4.4.3.", keep="4.4.3.", lines=2, right=R, align="justify",
      html="The application shall read the user’s stored stroke count from the web service at login and "
           f"after each successful upload. {new('Each use case counts at most 25 strokes toward that count (D14).')}"),
    E(8, "4.4.3.1.", keep="4.4.3.1.", lines=2, right=R, align="justify",
      html="While the count is below 50, the application shall stay in enrollment: upload the stroke, do "
           f"not call the classifier, and show the count against 50{new(', and the active use case’s share against 25')}."),
    E(14, "7.4.3.", keep="7.4.3.", right=R,
      html=f"A user with fewer than 50 non-legacy strokes {new('(at most 25 per use case)')} shall be "
           "excluded from training."),
    E(20, "defect.", x_min=55, right=R,
      html=f"defect. {new('The cap of 25 strokes per use case (D14) is derived from the same value.')}"),
]


def revise_cover(doc: pymupdf.Document) -> None:
    """Replace the revision box with one listing Rev 4 above the Rev 3 and Rev 2 entries."""
    page = doc[0]
    box = next(d["rect"] for d in page.get_drawings()
               if d.get("color") and d["rect"].width > 300 and d["rect"].y0 > 400)
    page.add_redact_annot(box + (-1, -1, 1, 1), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)

    size, pitch = 9.4, 12.6
    above = max(l.bbox.y1 for l in lines_of(page) if l.bbox.y1 < box.y0)
    box = pymupdf.Rect(box.x0, above + 22, box.x1, box.y1)
    rev4 = (
        '<p style="color:#1f4e79"><b>Revision 4 &#xb7; December 2, 2026</b></p>'
        '<p style="margin-top:3pt">Changes from Revision 3 are marked in purple: '
        f'{new("underlined text")} is new, {gone("struck-through text")} is removed. They record '
        'decisions D14 (each use case counts at most 25 of the 50 enrollment strokes) and D15 '
        '(image comparison dropped) in docs/decisions.md. D16 (model tuning) changes no requirement.</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Changed:</b> 1.3.1, 2.1, 2.3.1, 2.4.1, 2.4.1.1 '
        '(withdrawn), 2.4.4.1, the 2.5 example, 4.1, 4.4.3, 4.4.3.1, 7.4.3, and 10.3.</p>'
    )
    rev3 = (
        '<p style="color:#1f4e79; margin-top:7pt"><b>Revision 3 &#xb7; November 26, 2026</b></p>'
        '<p style="margin-top:3pt">Changes from Revision 2 are marked in place with '
        '<ins>underlined blue text</ins>. They record team decision D12 (docs/decisions.md): '
        'authentication uses one model per enrolled user instead of a multi-class classifier. '
        'Requirement numbers are unchanged.</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Changed:</b> 6.3.2 (match), the 6.5 example, '
        '7.2.1, 7.3.2, 7.3.3, 7.4.4, and 7.4.6.1.</p>'
    )
    rev2 = (
        '<p style="color:#1f4e79; margin-top:7pt"><b>Revision 2 &#xb7; October 27, 2026</b></p>'
        '<p style="margin-top:3pt">Changes from Revision 1 are marked in place: '
        '<del>struck-through red text</del> has been removed, and <span class="added">underlined '
        'green text</span> has been added.</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Removed:</b> testing and verification '
        'content, per instructor feedback (1.1, 3.4.3, 3.5, 6.2.3, 8.2.4, and Section 9).</p>'
        '<p style="margin-left:14pt; margin-top:2pt"><b>Added:</b> finger orientation per touch '
        'point and phone orientation per stroke (2.4.2.1, 4.3.3, 4.4.2, 4.4.2.2), which features '
        '3.4.1.3.7, 3.4.1.3.29, and 3.4.1.3.30 require.</p>'
    )
    inner = pymupdf.Rect(box.x0 + 12.7, box.y0 + 8, box.x1 - 12, box.y0 + 330)
    text_end = html_box(page, inner, rev4 + rev3 + rev2, size, pitch)
    page.draw_rect(pymupdf.Rect(box.x0, box.y0, box.x1, text_end + 9), color=(0.6, 0.6, 0.6), width=0.75)
    for l in lines_of(page):
        if inner.y0 <= l.bbox.y0 <= text_end and l.text.startswith(("Changed:", "Removed:", "Added:")):
            dot(page, inner.x0 + 2.7, l.baseline)


# ---------------------------------------------------------------- SDD -> Revision 3

def tcell(page, start, x_min, right, html, lines=1, max_lines=None, pitch=10.5):
    return E(page, start, html=html, lines=lines, max_lines=max_lines, x_min=x_min, right=right,
             size=8.8, pitch=pitch)


SDD_EDITS = [
    E(1, "EE418 Software", right=SDD_RIGHT,
      html="EE418 Software Engineering Senior Design &#xb7; Christian Garrelts, Marqus McIntosh, "
           f"Brendan Kelley &#xb7; {new('Revision 3 (11.5)')}"),
    # 2.3 Limitations (D16)
    E(2, "Fixed false-reject rate.", lines=2, right=SDD_RIGHT,
      html=f"<b>Fixed false-reject rate.</b> Each user’s model treats about {gone('10%')} {new('20%')} of "
           "that user’s own strokes as outliers, so some genuine swipes are rejected; the K-of-N lock "
           f"absorbs isolated rejects (D12{new(', D16')})."),
    # 3.1 Design, 3.3 Traceability (D15)
    E(3, "Use cases, listed in", lines=3, right=SDD_RIGHT,
      html="<b>Use cases</b>, listed in a <code>UseCaseRegistry</code>: news (the Phase 1 WebView)"
           f"{gone(', image comparison (a <code>ViewPager2</code> of image pairs)')} and the swipe game "
           "(a custom View on a Choreographer loop, real points only, 2.2.3). Adding one takes a class, "
           f"a registry entry and a row in <code>use_cases</code> (2.4.2.2). {new('Image comparison was dropped (D15).')}"),
    tcell(3, "2.4.1.1–2.4.1.3", 57.0, 192.0, f"{gone('2.4.1.1–')}{new('2.4.1.2–')}2.4.1.3"),
    tcell(3, "Image comparison, swipe", 196.0, 555.0,
          f"{gone('Image comparison,')} {new('Swipe')} game and news use cases"),
    # 4.3 Traceability (D16)
    tcell(4, "Phase 1 features are named", 162.0, 556.0,
          "Phase 1 features are named members of <code>FeatureName</code>, used by the baseline "
          f"{new('and the per-user model (D16)')}"),
    # 5.1 Design (D14)
    E(4, "Login.", lines=3, right=SDD_RIGHT,
      html="<b>Login.</b> The app checks for a positive integer locally (4.2.1), calls "
           "<code>POST /users</code> (201 new, 200 existing), then <code>GET /users/{id}/count</code>, "
           f"which returns <code>{{count, required}}</code> {new('and each use case’s count and cap (D14)')}. "
           "The mode follows from that server count; the phone never keeps its own (4.4.1–4.4.3)."),
    E(4, "Status strip.", lines=2, right=SDD_RIGHT,
      html="<b>Status strip.</b> It sits above <code>SwipeCaptureLayout</code>, never over the swipe area, "
           "and reads <code>Enrollment 47/50 · Pending 1</code> or <code>Verification · Match 12 · No match 2 "
           f"· Pending 0</code> (4.4.6){new(', plus the use case’s share in enrollment (D14)')}."),
    # 7.1 Design, endpoint table (D14)
    tcell(6, "200 {count, required}", 363.0, 556.0,
          f"200 <code>{{count, required, {new('byUseCase…')}}}</code>; 404"),
    # 8 and 8.1 (D16, D14)
    E(7, "The trainer fits one scaled", lines=2, right=SDD_RIGHT,
      html=f"The trainer fits an Isolation Forest per user on {new('12 of the 30 features')}, compares it "
           f"with the Phase 1 KNN on held-out strokes {new('and unseen strangers (D16)')}, and records both "
           "in <code>model_versions</code>; the service serves the current version from memory."),
    E(7, "2. Exclude users", keep="2.", right=SDD_RIGHT,
      html=f"Exclude users under 50 strokes{new(', counting at most 25 per use case (D14)')}, naming each "
           "and the reason (7.4.3)."),
    E(7, "Fit StandardScaler", x_min=68.0, right=SDD_RIGHT,
      html="Fit <code>StandardScaler</code> + <code>IsolationForest</code> per user on its training "
           f"strokes ({new('12 features,')} 100 trees, contamination {new('0.2')})."),
    E(7, "Save the model file", x_min=68.0, lines=2, right=SDD_RIGHT,
      html="Save the model file, then insert its <code>model_versions</code> row. It becomes "
           f"<code>current</code> only if {new('its equal error rate against unseen strangers beats the baseline’s, or fewer than 3 users are trained')}; "
           f"otherwise it stays a <code>candidate</code> (7.4.4, 7.4.7{new(', D16')})."),
    # 8.2 Options considered (D16)
    cell(8, "About 10% FRR by design", "cons", f"About {gone('10%')} {new('20%')} FRR by design "
         f"(contamination{new(', D16')})", lines=2),
    # 10 Non-functional, 11.1 Interaction chains (D14, D16)
    tcell(9, "One selector and status strip", 133.0, 556.0,
          "One selector and status strip; capture work off the UI thread; "
          f"{new('each use case counts up to 25 of the 50 (D14)')}"),
    tcell(9, "Section 8 baseline report", 133.0, 556.0,
          f"Section 8 baseline report{new(', stranger test and evaluate.py (D16)')} and Section 9 replay report"),
    tcell(9, "ENROLL_MIN = 50", 113.0, 556.0, lines=2,
          html="<code>ENROLL_MIN = 50</code> is defined once on the server, sent to the app as "
               "<code>required</code>, and used by <code>/authenticate</code> and the trainer"
               f"{new('; each use case counts at most 25 of it (D14)')}"),
    # 11.2 Design decisions (D14, D16)
    tcell(10, "Phase 2 (non-legacy) strokes", 135.0, 317.0, lines=2, max_lines=3, pitch=10.9,
          html="Phase 2 (non-legacy) strokes only, for both the app's count and the trainer"
               f"{new(', at most 25 per use case (D14)')}"),
    tcell(10, "A new version becomes", 135.0, 317.0, lines=4, pitch=10.9,
          html=f"A new version becomes <code>current</code> only if {new('its EER on unseen strangers beats the baseline’s, or under 3 users are trained (D16)')}; "
               "otherwise it is stored as <code>candidate</code> and the previous model stays live"),
    tcell(10, "Both models are scored", 326.0, 553.0, lines=4, pitch=10.9,
          html=f"{new('The task is verification, and a KNN cannot reject a person it has never seen, so both are scored on held-out users (D16).')} "
               "The one-time refit that adds a newly enrolled user (7.4.6.1) is always promoted, since "
               "that user must be served"),
]


def revise_sdd_11_4(doc: pymupdf.Document) -> None:
    """Rewrite 11.4 Requirement changes and 11.5 Revision history with the D14-D16 entries."""
    page = doc[9]
    heading = next(l for l in lines_of(page) if l.text.startswith("11.4 Requirement changes"))
    last = next(l for l in lines_of(page) if l.text.startswith("Revision 1, October 27"))
    page.add_redact_annot(pymupdf.Rect(50, heading.bbox.y0 - 1, 562, last.bbox.y1 + 1), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
    item = '<p style="margin-top:2pt; margin-left:16pt">'
    html = (
        '<p style="font-size:10.5pt"><b><ins>11.4 Requirement changes</ins></b></p>'
        '<p style="margin-top:4.5pt; margin-left:16pt"><ins><b>Orientation capture (4.4.2).</b> Features '
        '7, 29 and 30 need finger orientation per point and phone orientation per stroke. Requirements '
        'Book Rev 2 added both.</ins></p>'
        f'{item}<ins><b>One model per user (D12).</b> 6.3.2, 7.2.1, 7.3.2, 7.3.3, 7.4.4 and 7.4.6.1 now '
        'describe a per-user model instead of a multi-class classifier; Requirements Book Rev 3 makes '
        'the change.</ins></p>'
        f'{item}' + new('<b>Balanced enrollment (D14).</b> Each use case counts at most 25 of the 50 '
                        'strokes; Requirements Book Rev 4 changes 4.4.3, 4.4.3.1, 7.4.3 and 10.3.') + '</p>'
        f'{item}' + new('<b>Image comparison dropped (D15).</b> 2.4.1 now asks for one swipe use case '
                        'besides news, 2.4.1.1 is withdrawn, and 2.4.4.1 lists news and swipe-game (Rev 4).') + '</p>'
        f'{item}' + new('<b>Tuned verifier (D16).</b> The per-user model uses the 11 Phase 1 features and '
                        'finger orientation with contamination 0.2, and promotion compares the equal error '
                        'rate on unseen strangers with the baseline. No requirement changes: 7.4.5.2 and '
                        '9.8.1 still report against the baseline.') + '</p>'
        '<p style="font-size:10.5pt; margin-top:9pt"><b><ins>11.5 Revision history</ins></b></p>'
        '<p style="margin-top:4.5pt; margin-left:16pt">' + new(
            '<b>Revision 3, December 2, 2026.</b> Sections 1, 2.3, 3.1, 3.3, 4.3, 5.1, 7.1, 8, 8.1, 8.2, '
            '10, 11.1, 11.2 and 11.4 changed for D14, D15 and D16 (docs/decisions.md). Changes are '
            'purple: underlined text is new, struck-through text is removed.') + '</p>'
        f'{item}<ins><b>Revision 2, November 26, 2026.</b> Sections 2.3, 7.1, 8, 8.1, 8.2, 11.2 and 11.4 '
        'changed for the per-user Isolation Forest (docs/decisions.md D12). Changed text is underlined '
        'in blue.</ins></p>'
        f'{item}<ins><b>Revision 1, October 27, 2026.</b> First issue.</ins></p>'
    )
    top = heading.baseline - baseline_offset(10.5, 13.5)
    html_box(page, pymupdf.Rect(heading.bbox.x0, top, SDD_RIGHT, top + 330), html, 10.0, 12.8)
    starts = ("Orientation capture", "One model per", "Balanced enrollment", "Image comparison dropped",
              "Tuned verifier", "Revision 3,", "Revision 2,", "Revision 1,")
    for l in lines_of(page):
        if l.bbox.y0 > heading.bbox.y1 and l.text.startswith(starts):
            dot(page, 57.0, l.baseline)


# ---------------------------------------------------------------- main

def main() -> int:
    req = _from_git(REQ_IN)
    revise_cover(req)
    for e in REQ_EDITS:
        revise(req, e)
    req.set_metadata({**req.metadata, "title": "Touchalytics Phase 2 Software Requirements Book, Rev 4"})
    req.subset_fonts()
    req.save(REQ_OUT, garbage=3, deflate=True)

    sdd = _from_git(SDD_IN)
    for e in SDD_EDITS:
        revise(sdd, e)
    revise_sdd_11_4(sdd)
    sdd.set_metadata({**sdd.metadata, "title": "Touchalytics Phase 2 Software Design Document, Revision 3"})
    sdd.subset_fonts()
    sdd.save(SDD_OUT, garbage=3, deflate=True)
    print(f"wrote {REQ_OUT.relative_to(ROOT)} and {SDD_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
