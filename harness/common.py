"""Shared utilities for the benchmark harness: env/keys, document extraction,
token counting, generation, and the LLM judge."""
import os
import re
import json
import time
import glob
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent  # repo root
load_dotenv(ROOT / ".env")

import tiktoken
from openai import OpenAI

# --- config (override via env). Generation/judging route through OpenRouter. ---
GEN_MODEL = os.getenv("BENCH_GEN_MODEL", "deepseek/deepseek-v3.2")
JUDGE_MODEL = os.getenv("BENCH_JUDGE_MODEL", "meta-llama/llama-3.3-70b-instruct")

_enc = tiktoken.get_encoding("cl100k_base")
# Bounded timeout + retries so a single stalled OpenRouter call fails fast (and the caller
# degrades) instead of hanging the whole sweep on the SDK's 600s-x-retries default.
_GEN_TIMEOUT = float(os.getenv("BENCH_GEN_TIMEOUT", "100"))
_client = OpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1",
    timeout=_GEN_TIMEOUT,
    max_retries=2,
)


def count_tokens(text: str) -> int:
    return len(_enc.encode(text or ""))


def claude_generate(system: str, user: str, model: str = GEN_MODEL,
                    max_tokens: int = 1024, temperature: float = 0.0) -> dict:
    """Single-shot generation via OpenRouter. Returns text + token usage + latency.

    temperature defaults to 0.0 (greedy) for REPRODUCIBILITY: every benchmark
    runner both generates answers and LLM-judges through this one function, so
    a nonzero default made every run reshuffle which questions passed --
    measured noise where the same questions flipped correct<->wrong across
    identical code/runs. That noise makes it impossible to tell a real
    retrieval/prompt improvement from sampling luck. Deterministic decoding is
    also what the Mem0/Zep public LoCoMo evals use, so it keeps our numbers
    comparable to their reported baselines."""
    t0 = time.perf_counter()
    resp = _client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    dt = time.perf_counter() - t0
    text = resp.choices[0].message.content or ""
    return {
        "text": text,
        "input_tokens": resp.usage.prompt_tokens,
        "output_tokens": resp.usage.completion_tokens,
        "latency_s": dt,
    }


# --- document extraction ---
def extract_docx(path: str) -> str:
    import docx
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "\n".join(parts)


def extract_pdf(path: str) -> str:
    from pypdf import PdfReader
    r = PdfReader(path)
    return "\n".join((pg.extract_text() or "") for pg in r.pages)


def load_docs() -> dict:
    """Returns {filename: full_text} for every file in data/docs/."""
    docs = {}
    for p in sorted(glob.glob(str(ROOT / "data" / "docs" / "*"))):
        ext = Path(p).suffix.lower()
        if ext == ".docx":
            txt = extract_docx(p)
        elif ext == ".pdf":
            txt = extract_pdf(p)
        else:
            txt = Path(p).read_text(encoding="utf-8", errors="ignore")
        docs[Path(p).name] = txt
    return docs


def load_questions() -> list:
    return json.loads((ROOT / "data" / "questions.json").read_text(encoding="utf-8"))


# --- LLM judge (blind to which adapter produced the answer) ---
JUDGE_SYS = """You are a strict evaluator. You are given reference source documents, a question, and a candidate answer. Score the candidate answer's correctness and completeness ONLY against the reference documents, on a 1-5 scale:
5 = fully correct and complete, well grounded in the documents
4 = correct with minor omissions
3 = partially correct: notable gaps or one clear error
2 = mostly incorrect or misses the core of the question
1 = wrong, irrelevant, or hallucinated
Reply with ONLY JSON: {"score": <int 1-5>, "justification": "<one sentence>"}"""


def judge(question: str, answer: str, reference: str, model: str = JUDGE_MODEL) -> dict:
    user = (
        f"REFERENCE DOCUMENTS:\n{reference}\n\n"
        f"QUESTION:\n{question}\n\n"
        f"CANDIDATE ANSWER:\n{answer}\n\nScore now."
    )
    out = claude_generate(JUDGE_SYS, user, model=model, max_tokens=300)
    txt = out["text"].strip()
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        return json.loads(m.group(0)) if m else {"score": None, "justification": txt}
    except Exception:
        return {"score": None, "justification": txt}
