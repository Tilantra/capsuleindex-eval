"""Sim-style gold-document coverage@k report for realworld checkpoint files.

Complements the judge/RAGAS numbers with the strict retrieval metric used by
generate_distractors / coverage: for each question, what fraction of its
expected_sources appear among the documents actually retrieved? Judge scores
hide partial retrieval (the LLM answers fluently from whatever arrived and
gets partial credit); this metric exposes it — a 3-doc question with only 2
docs retrieved scores 0.67 here no matter how good the answer sounded.

Attribution per system:
  - vector / mem0 prefix every context with "[docname]"
  - capsule embeds "## [docname] Node NNNN" section markers (extensions
    normalized to .md at ingest, so matching is by filename stem)
  - cognee returns raw chunk text with no markers -> attributed by exact
    content match against the corpus (whitespace/non-ascii normalized)

Usage:
  poetry run python benchmarks/realworld/coverage_report.py \
      [checkpoint.jsonl ...]     # default: results/realworld_checkpoint.jsonl

Writes results/realworld_coverage.csv and prints per-system tables.
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # benchmarks/
sys.path.insert(0, str(ROOT))

from common import load_docs  # noqa: E402

RESULTS_DIR = ROOT / "results"
DISTRACTOR_DIR = ROOT / "data" / "distractors"

QUESTION_TYPES = ["single_hop", "cross_document", "sequential_hop", "architectural"]


def _norm_text(t: str) -> str:
    """Collapse whitespace and drop non-ascii so encoding artifacts don't break matching."""
    return re.sub(r"\s+", " ", t.encode("ascii", "ignore").decode()).strip().lower()


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0].lower()


def build_corpus_index() -> dict:
    """{normalized doc text -> doc name} for content-based attribution."""
    docs = dict(load_docs())
    for p in sorted(DISTRACTOR_DIR.glob("*.md")):
        docs[p.name] = p.read_text(encoding="utf-8")
    return {name: _norm_text(text) for name, text in docs.items()}


def attribute_context(ctx: str, stems: dict, corpus_norm: dict) -> set:
    """Return the set of corpus doc names a retrieved context came from."""
    found = set()
    for marker in re.findall(r"\[([^\]]+)\]", ctx[:4000]):
        hit = stems.get(_stem(marker))
        if hit:
            found.add(hit)
    if found:
        return found
    # No filename markers (cognee): match a normalized snippet against doc texts.
    snippet = _norm_text(ctx)[:150]
    if len(snippet) >= 40:
        for name, text in corpus_norm.items():
            if snippet in text:
                found.add(name)
                break
    return found


def coverage_summary(rows: list) -> dict:
    """{system: {"overall": float, <question_type>: float, "avg_nongold_docs": float}}
    for checkpoint-shaped rows. Used by run_realworld.write_reports."""
    questions = {q["id"]: q for q in json.loads((ROOT / "data" / "questions.json").read_text(encoding="utf-8"))}
    corpus_norm = build_corpus_index()
    stems = {_stem(name): name for name in corpus_norm}
    per_system = defaultdict(list)
    for r in rows:
        per_system[r["system"]].append(r)
    summary = {}
    for system, rs in per_system.items():
        cov = defaultdict(list)
        nongold = []
        for r in rs:
            q = questions.get(r["question_id"])
            if q is None:
                continue
            needed = set(q["expected_sources"])
            got = set()
            for ctx in r["contexts"]:
                got |= attribute_context(ctx, stems, corpus_norm)
            cov["overall"].append(len(needed & got) / len(needed) if needed else 1.0)
            cov[q["type"]].append(cov["overall"][-1])
            nongold.append(len(got - needed))
        summary[system] = {t: round(sum(v) / len(v), 3) for t, v in cov.items()}
        summary[system]["avg_nongold_docs"] = round(sum(nongold) / len(nongold), 2) if nongold else 0.0
    return summary


def report(checkpoint_path: Path, questions: dict, stems: dict, corpus_norm: dict) -> list:
    rows = [json.loads(l) for l in checkpoint_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    per_system = defaultdict(list)
    for r in rows:
        per_system[r["system"]].append(r)

    print(f"\n=== {checkpoint_path.name} ({len(rows)} rows) ===")
    print(f"{'system':10s} {'overall':>8s} " + " ".join(f"{t[:9]:>9s}" for t in QUESTION_TYPES)
          + f" {'nongold@k':>9s} {'unattrib':>8s}")
    for system in sorted(per_system):
        cov = defaultdict(list)
        nongold = []
        unattributed = 0
        for r in per_system[system]:
            q = questions.get(r["question_id"])
            if q is None:
                continue
            needed = set(q["expected_sources"])
            got = set()
            for ctx in r["contexts"]:
                docs = attribute_context(ctx, stems, corpus_norm)
                if not docs and ctx.strip():
                    unattributed += 1
                got |= docs
            c = len(needed & got) / len(needed) if needed else 1.0
            cov["overall"].append(c)
            cov[q["type"]].append(c)
            nongold.append(len(got - needed))
        line = {
            "checkpoint": checkpoint_path.name,
            "system": system,
            "overall": round(sum(cov["overall"]) / len(cov["overall"]), 3),
            "avg_nongold_docs": round(sum(nongold) / len(nongold), 2),
            "unattributed_contexts": unattributed,
        }
        for t in QUESTION_TYPES:
            line[t] = round(sum(cov[t]) / len(cov[t]), 3) if cov[t] else ""
        out.append(line)
        print(f"{system:10s} {line['overall']:>8.2f} "
              + " ".join(f"{line[t]:>9.2f}" if line[t] != "" else f"{'--':>9s}" for t in QUESTION_TYPES)
              + f" {line['avg_nongold_docs']:>9.2f} {unattributed:>8d}")
    return out


def main():
    paths = [Path(p) for p in sys.argv[1:]] or [RESULTS_DIR / "realworld_checkpoint.jsonl"]
    questions = {q["id"]: q for q in json.loads((ROOT / "data" / "questions.json").read_text(encoding="utf-8"))}
    corpus_norm = build_corpus_index()
    stems = {_stem(name): name for name in corpus_norm}

    all_rows = []
    for p in paths:
        all_rows.extend(report(p, questions, stems, corpus_norm))

    out_csv = RESULTS_DIR / "realworld_coverage.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    print(f"\nWrote {out_csv}")


if __name__ == "__main__":
    main()
