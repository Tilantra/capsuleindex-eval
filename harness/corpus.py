"""Phase 0 corpus: the 6 gold docs + N distractors (see generate_distractors.py
and samedomain.py for how the distractor pool is built)."""
from __future__ import annotations

from common import ROOT, load_docs  # noqa: E402
from samedomain import ensure_samedomain  # noqa: E402
from generate_distractors import ensure_distractors  # noqa: E402

from base import Doc  # noqa: E402

GOLD_DIR = ROOT / "data" / "docs"

# Docs 0..GENERIC_CORPUS_SIZE-1 are gold + generic distractors, EXACTLY as in
# every run up to the 500-doc benchmark -- keeping this prefix stable is what
# lets incremental ingestion reuse the existing 500-doc stores. Docs beyond it
# are same-domain distractors (see samedomain.py), added to harden the test.
GENERIC_CORPUS_SIZE = 500


def build_corpus(n_total: int) -> list[Doc]:
    gold = load_docs()  # {filename: text}
    # path is set for gold docs so adapters can reach the original file when the
    # extracted plain text isn't enough (e.g. a PageIndex-style adapter needing
    # the real PDF for native table-of-contents detection, or markdown headings
    # reconstructed from the real .docx)
    docs = [Doc(name=n, text=t, path=GOLD_DIR / n) for n, t in gold.items()]
    n_generic = max(0, min(n_total, GENERIC_CORPUS_SIZE) - len(docs))
    for name, text in ensure_distractors(n_generic):
        docs.append(Doc(name=name, text=text))
    n_same = max(0, n_total - GENERIC_CORPUS_SIZE)
    for name, text in ensure_samedomain(n_same):
        docs.append(Doc(name=name, text=text))
    return docs[:n_total]


def gold_names() -> set[str]:
    return set(load_docs().keys())
