"""Phase 0 vertical slice orchestrator (plan §10, §14 Phase 0): 4 adapters
(capsule, mem0, cognee, vector) over a small shared corpus/question set, all
answered by the shared model and scored by the shared RAGAS layer.

Ingest-once-persist: each adapter's load() is tried first; only ingest() on a
miss. Crash-safe: per-(adapter,question) results are checkpointed to a JSONL
file and skipped on resume.

Usage:
  poetry run python benchmarks/realworld/run_realworld.py --n-docs 20 --n-questions 5
  poetry run python benchmarks/realworld/run_realworld.py --systems vector,capsule
  poetry run python benchmarks/realworld/run_realworld.py --teardown   # after you're done experimenting
"""
import argparse
import asyncio
import csv
import json
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters"))
sys.path.insert(0, str(ROOT.parent))  # benchmarks/, for common.py / ragas_scoring.py

from corpus import build_corpus  # noqa: E402
from common import load_questions, count_tokens, claude_generate, judge, _enc  # noqa: E402
import ragas_scoring  # noqa: E402

RESULTS_DIR = ROOT.parent / "results"
CHECKPOINT_PATH = RESULTS_DIR / "realworld_checkpoint.jsonl"

# Shared retrieval token budget (plan §3): held CONSTANT across every system so the
# comparison isolates retrieval *quality*, not who dumps the most context. Enforced here,
# uniformly, rather than trusting each adapter -- capsule's router otherwise concatenates
# several full per-doc contexts (~7k tokens) and tanks its own precision.
CTX_TOKEN_BUDGET = int(os.getenv("BENCH_CTX_BUDGET", "3000"))


def apply_context_budget(contexts: list[str], budget: int = CTX_TOKEN_BUDGET) -> list[str]:
    """Keep whole context items until the budget is hit. A single oversized item is
    hard-truncated to the budget so no system can exceed it."""
    out, used = [], 0
    for c in contexts:
        t = count_tokens(c)
        if not out and t > budget:                      # first item already too big
            return [_enc.decode(_enc.encode(c)[:budget])]
        if out and used + t > budget:
            break
        out.append(c)
        used += t
    return out or [""]

ANSWER_SYS = (
    "Answer the user's question using ONLY the provided context. Be specific and cite "
    "which source document supports each point. If the context is insufficient, say so."
)

# CapsuleIndex was one of the four systems this harness ran, but its adapter
# (capsule_adapter.py) wraps the proprietary CapsuleIndex engine and is NOT
# included in this public repo. Its raw per-question outputs ARE included, in
# outputs/realworld_checkpoint_550doc.jsonl, so its scores can be re-judged
# exactly like every other system's. Only the open-source competitors and the
# vector baseline are runnable end-to-end here.
ALL_SYSTEMS = ["vector", "mem0", "cognee"]


def build_adapter(name: str):
    if name == "vector":
        from vector_adapter import VectorAdapter
        return VectorAdapter()
    if name == "mem0":
        from mem0_adapter import Mem0Adapter
        return Mem0Adapter()
    if name == "cognee":
        from cognee_adapter import CogneeAdapter
        return CogneeAdapter()
    if name == "capsule":
        raise NotImplementedError(
            "CapsuleIndex is proprietary and its adapter is not included in this "
            "public repo. Its outputs for all 67 questions are in "
            "outputs/realworld_checkpoint_550doc.jsonl -- re-judge them directly "
            "(see README 'Reproducing the numbers, Option A')."
        )
    raise ValueError(f"unknown system {name!r}")


def load_checkpoint() -> set:
    if not CHECKPOINT_PATH.exists():
        return set()
    done = set()
    for line in CHECKPOINT_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            done.add((row["system"], row["question_id"]))
    return done


def append_checkpoint(row: dict) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(CHECKPOINT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def read_checkpoint_rows() -> list:
    if not CHECKPOINT_PATH.exists():
        return []
    return [json.loads(line) for line in CHECKPOINT_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


async def run_system(name: str, corpus, questions, done: set, ingest_stats: list) -> None:
    print(f"\n===== {name} =====")
    adapter = build_adapter(name)

    t0 = time.perf_counter()
    loaded = await adapter.load()
    if loaded:
        # Incremental-ingest path: diff the requested corpus against what's
        # already ingested and only send the delta -- lets a bigger corpus
        # (e.g. growing 100 -> 500 docs) build on a prior run instead of
        # re-paying ingestion cost/time for docs already indexed.
        already = await adapter.ingested_names()
        delta = [d for d in corpus if d.name not in already]
        if not delta:
            print(f"  loaded persisted index ({time.perf_counter()-t0:.1f}s), "
                  f"{len(already)} docs, nothing new to ingest")
        else:
            print(f"  loaded persisted index, {len(already)} docs already ingested, "
                  f"incrementally ingesting {len(delta)} new docs...")
            stats = await adapter.ingest(delta)
            await adapter.persist()
            print(f"  incremental ingest done: {stats}")
            ingest_stats.append(stats)
    else:
        print(f"  ingesting {len(corpus)} docs...")
        stats = await adapter.ingest(corpus)
        await adapter.persist()
        print(f"  ingest done: {stats}")
        ingest_stats.append(stats)

    for q in questions:
        qid, qtext = q["id"], q["question"]
        if (name, qid) in done:
            continue
        t0 = time.perf_counter()
        try:
            contexts = await adapter.retrieve(qtext, k=6)
        except Exception as e:
            contexts = [f"[retrieval error: {e}]"]
        retrieval_s = time.perf_counter() - t0
        contexts = apply_context_budget(contexts)   # shared ~2k budget, all systems (plan §3)
        context_str = "\n\n".join(contexts)

        # to_thread: claude_generate/judge are blocking sync calls (shared OpenAI
        # client). Running them inline would stall the whole event loop for their
        # duration, which -- now that main() gathers all systems concurrently --
        # would serialize every system's question loop behind whichever one is
        # mid-call. The underlying OpenAI SDK client is thread-safe for concurrent
        # use, so offloading to a thread lets systems' question loops actually overlap.
        g = await asyncio.to_thread(claude_generate, ANSWER_SYS, f"{context_str}\n\nQUESTION: {qtext}")
        jscore = (await asyncio.to_thread(judge, qtext, g["text"], q.get("ground_truth", ""))).get("score")

        row = {
            "system": name, "question_id": qid, "question": qtext,
            "answer": g["text"], "contexts": contexts,
            "ground_truth": q.get("ground_truth", ""),
            "retrieval_latency_s": round(retrieval_s, 3),
            "generation_latency_s": round(g["latency_s"], 3),
            "input_tokens": g["input_tokens"], "output_tokens": g["output_tokens"],
            "context_tokens": count_tokens(context_str),
            "judge_score": jscore,
        }
        append_checkpoint(row)
        done.add((name, qid))
        print(f"  {qid}: judge={jscore} ctx_tok={row['context_tokens']} ret_s={retrieval_s:.2f}")

    # release the persistent worker (mem0/cognee) once this system's queries are done
    close = getattr(adapter, "close", None)
    if callable(close):
        close()


def write_reports(ingest_stats: list) -> None:
    rows = read_checkpoint_rows()
    RESULTS_DIR.mkdir(exist_ok=True)

    quality_path = RESULTS_DIR / "realworld_quality.csv"
    with open(quality_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["system", "question_id", "judge_score",
                                           "retrieval_latency_s", "generation_latency_s",
                                           "input_tokens", "output_tokens", "context_tokens"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in w.fieldnames})
    print(f"\nWrote {quality_path}")

    ingest_path = RESULTS_DIR / "realworld_ingest.csv"
    if not ingest_stats and ingest_path.exists():
        # query-only re-run (indexes loaded): keep the ingest CSV from the ingest run
        print(f"(kept existing {ingest_path} -- no re-ingest this run)")
    else:
        with open(ingest_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["system", "n_docs", "seconds", "input_tokens", "output_tokens", "dollars", "extra"])
            for s in ingest_stats:
                w.writerow([s.system, s.n_docs, round(s.seconds, 2), s.input_tokens,
                            s.output_tokens, s.dollars, json.dumps(s.extra)])
        print(f"Wrote {ingest_path}")

    by_system = {}
    for r in rows:
        by_system.setdefault(r["system"], []).append(r)
    for name, records in by_system.items():
        ragas_records = [{"question": r["question"], "answer": r["answer"],
                           "contexts": r["contexts"], "ground_truth": r["ground_truth"]}
                          for r in records]
        scores = ragas_scoring.score_records(ragas_records)
        print(f"\n[{name}] RAGAS: {scores}")
        valid = [r["judge_score"] for r in records
                 if r["judge_score"] and 1 <= r["judge_score"] <= 5]
        avg_judge = sum(valid) / max(1, len(valid))
        avg_ctx_tok = sum(r["context_tokens"] for r in records) / len(records)
        print(f"[{name}] avg judge={avg_judge:.2f} ({len(valid)} valid)  avg context_tokens={avg_ctx_tok:.0f}")

    # Strict gold-document coverage@k (mechanical, no LLM): the metric that
    # exposes partial multi-doc retrieval which fluent generation hides from
    # judge/RAGAS scores. See coverage_report.py.
    import coverage_report
    for name, summary in sorted(coverage_report.coverage_summary(rows).items()):
        print(f"[{name}] coverage@k: {summary}")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-docs", type=int, default=20)
    ap.add_argument("--n-questions", type=int, default=5)
    ap.add_argument("--systems", type=str, default=",".join(ALL_SYSTEMS))
    ap.add_argument("--teardown", action="store_true", help="delete each system's bench-isolated state after the run")
    args = ap.parse_args()

    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    corpus = build_corpus(args.n_docs)
    questions = load_questions()[:args.n_questions]
    print(f"corpus: {len(corpus)} docs, questions: {len(questions)}, systems: {systems}")

    done = load_checkpoint()
    ingest_stats = []

    # Systems are already isolated (separate subprocess venvs/stores for
    # mem0/cognee/capsule's PageIndex-OSS workers, in-memory for vector), so
    # running them concurrently is safe and turns total wall-clock from
    # sum(system times) into ~max(system times). Each system's worker also gets
    # its own key from the OPENROUTER_API_KEYS pool (see mem0/cognee/
    # pageindex_oss_service.py) so they don't contend on one key's rate limit.
    await asyncio.gather(*(
        run_system(name, corpus, questions, done, ingest_stats) for name in systems
    ))

    write_reports(ingest_stats)

    if args.teardown:
        for name in systems:
            print(f"[teardown] {name}")
            await build_adapter(name).teardown()


if __name__ == "__main__":
    asyncio.run(main())
