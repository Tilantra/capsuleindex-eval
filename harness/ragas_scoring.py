"""RAGAS scoring wired to this project's stack: the judging LLM routes through
OpenRouter (same provider the rest of the benchmark uses), and embeddings run
locally via MiniLM so answer-relevancy costs no API calls.

Exposes `score_records(records)` -> per-strategy aggregate of the four RAGAS
retrieval/answer metrics, with per-row error isolation so one flaky judge call
never aborts a sweep. The mechanical recall@k and the 1-5 LLM judge live in
common.py / the sweep driver; this module is *only* the RAGAS layer.

A `record` is a dict: {question, answer, contexts (list[str]), ground_truth}.
"""
import os
import warnings

warnings.filterwarnings("ignore")
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from common import ROOT  # noqa: E402  (loads .env)

import nest_asyncio  # noqa: E402
nest_asyncio.apply()

RAGAS_MODEL = os.getenv("BENCH_RAGAS_MODEL", "deepseek/deepseek-v3.2")
_EMB_MODEL = os.getenv("BENCH_RAGAS_EMB", "all-MiniLM-L6-v2")

_ragas_llm = None
_ragas_emb = None


def _llm():
    global _ragas_llm
    if _ragas_llm is None:
        from langchain_openai import ChatOpenAI
        from ragas.llms import LangchainLLMWrapper
        chat = ChatOpenAI(
            model=RAGAS_MODEL,
            temperature=0.0,
            api_key=os.getenv("OPENROUTER_API_KEY"),
            base_url="https://openrouter.ai/api/v1",
            timeout=180,
            max_retries=2,
            # RAGAS expects complete JSON back; without an explicit cap Llama on OpenRouter
            # truncates and raises LLMDidNotFinishException. Give it ample room.
            max_tokens=int(os.getenv("BENCH_RAGAS_MAX_TOKENS", "4096")),
        )
        _ragas_llm = LangchainLLMWrapper(chat)
    return _ragas_llm


def _emb():
    global _ragas_emb
    if _ragas_emb is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper
        _ragas_emb = LangchainEmbeddingsWrapper(
            HuggingFaceEmbeddings(model_name=_EMB_MODEL)
        )
    return _ragas_emb


# the four metrics that compare a retriever+generator fairly across strategies:
#   context_precision / context_recall score RETRIEVAL quality (the core question),
#   faithfulness / answer_relevancy score the GENERATED answer.
def _metrics():
    from ragas.metrics import (
        faithfulness, answer_relevancy, context_precision, context_recall,
    )
    return {
        "context_precision": context_precision,
        "context_recall": context_recall,
        "faithfulness": faithfulness,
        "answer_relevancy": answer_relevancy,
    }


def score_records(records: list) -> dict:
    """records -> {metric_name: mean_over_rows}. Rows that error out are dropped
    per-metric (NaN), so a partial failure still yields aggregates."""
    if not records:
        return {}
    from ragas import evaluate
    from ragas.dataset_schema import SingleTurnSample, EvaluationDataset
    import numpy as np

    samples = [
        SingleTurnSample(
            user_input=r["question"],
            response=r.get("answer") or "",
            retrieved_contexts=[c for c in (r.get("contexts") or []) if c and c.strip()] or [" "],
            reference=r.get("ground_truth") or "",
        )
        for r in records
    ]
    ds = EvaluationDataset(samples=samples)
    metrics = _metrics()
    from ragas.run_config import RunConfig
    # Llama via OpenRouter is slower and rate-limits sooner than Claude, so give each
    # metric job more time and dial back concurrency (the default 180s/16-workers times
    # out on large contexts like the 'direct' baseline).
    run_config = RunConfig(
        timeout=int(os.getenv("BENCH_RAGAS_TIMEOUT", "420")),
        max_workers=int(os.getenv("BENCH_RAGAS_WORKERS", "2")),
        max_retries=3,
    )
    result = evaluate(
        dataset=ds,
        metrics=list(metrics.values()),
        llm=_llm(),
        embeddings=_emb(),
        show_progress=False,
        raise_exceptions=False,
        run_config=run_config,
    )
    df = result.to_pandas()
    out = {}
    for name in metrics:
        if name in df.columns:
            vals = df[name].astype(float)
            out[name] = float(np.nanmean(vals)) if len(vals) else None
    return out


if __name__ == "__main__":
    # tiny self-test on 2 hand-made records (1 good, 1 bad answer)
    demo = [
        {"question": "What is the FCM daily message quota?",
         "answer": "The FCM account limit is 500,000 messages per day.",
         "contexts": ["The Notification Worker has a daily send quota. FCM: 500,000 messages per day (our account limit)."],
         "ground_truth": "The FCM account limit is 500,000 messages per day."},
        {"question": "How many active alerts can a user have?",
         "answer": "Users can have unlimited alerts.",
         "contexts": ["Users are limited to 20 active alerts at a time."],
         "ground_truth": "Users are limited to 20 active alerts at a time."},
    ]
    import json
    print(json.dumps(score_records(demo), indent=2))
