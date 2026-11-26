"""The specification PDFs carry decision D12 (docs/spec-revisions/apply_d12.py)."""
import re

import pytest

pymupdf = pytest.importorskip("pymupdf")

from contract import ROOT  # noqa: E402

REQ = ROOT / "docs" / "requirements-book-rev3-marked.pdf"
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
    "Revision 2 (11.5)", "Isolation Forest per enrolled user", "accuracy = 1 − (FAR + FRR) / 2",
    "Rejected (D12)", "Selected (D12)", "11.5 Revision history", "was trained on one user",
])
def test_sdd_carries_d12(new):
    assert new in text(SDD)
