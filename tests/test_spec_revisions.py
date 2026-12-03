"""The specification PDFs carry decisions D12 (docs/spec-revisions/apply_d12.py) and D14-D16
(apply_d14_d16.py): Requirements Book Rev 4 and SDD Revision 3."""
import re

import pytest

pymupdf = pytest.importorskip("pymupdf")

from contract import ROOT  # noqa: E402

REQ = ROOT / "docs" / "requirements-book-rev4-marked.pdf"
SDD = ROOT / "docs" / "software-design-document.pdf"


def text(path) -> str:
    with pymupdf.open(path) as doc:
        return re.sub(r"\s+", " ", " ".join(page.get_text() for page in doc))


@pytest.mark.parametrize("path, pages", [(REQ, 20), (SDD, 10)])
def test_page_count_unchanged(path, pages):
    with pymupdf.open(path) as doc:
        assert doc.page_count == pages


@pytest.mark.parametrize("old", [
    "classifier’s prediction equals", "multi-class classifier on the remaining", "model’s classes",
    "is classified as", "predicts a user ID",
])
def test_requirements_no_longer_describe_a_multi_class_model(old):
    assert old not in text(REQ)


@pytest.mark.parametrize("new", [
    "Revision 3 · November 26, 2026", "accepts the stroke as that user’s",
    "one model per enrolled user is acceptable", "fit one model per remaining user",
    "has no model in the current version", "scores the stroke with user 12’s model",
])
def test_requirements_carry_d12(new):
    assert new in text(REQ)


@pytest.mark.parametrize("old", [
    "RBF SVC", "grid search", "Closed-set classifier", "never the predicted user",
    "Scaling is the key change", "Proposed requirement change", "E misclassified",
])
def test_sdd_no_longer_describes_the_svm(old):
    assert old not in text(SDD)


@pytest.mark.parametrize("new", [
    "Isolation Forest per user", "accuracy = 1 − (FAR + FRR) / 2",
    "Rejected (D12)", "Selected (D12)", "11.5 Revision history",
])
def test_sdd_carries_d12(new):
    assert new in text(SDD)


@pytest.mark.parametrize("new", [
    "Revision 4 · December 2, 2026", "Withdrawn (D15).", "Each use case counts at most 25 strokes toward that count (D14).",
    "(at most 25 per use case)", "The cap of 25 strokes per use case (D14)",
])
def test_requirements_carry_d14_d15(new):
    assert new in text(REQ)


@pytest.mark.parametrize("new", [
    "Revision 3 (11.5)", "12 of the 30 features", "unseen strangers", "Balanced enrollment (D14).",
    "Image comparison dropped (D15).", "Tuned verifier (D16).", "Revision 3, December 2, 2026.",
])
def test_sdd_carries_d14_to_d16(new):
    assert new in text(SDD)
