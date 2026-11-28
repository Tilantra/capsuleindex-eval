"""MuSiQue sample: answer and score, in the setup MeMo (arXiv 2605.15156) reports.

Every configuration answers the same 100 questions with the same answering
model and prompt, and is scored by the same judge. What changes is where the
context comes from:

  gold        only the paragraphs MuSiQue marks as needed: the ceiling for that
              answering model (MeMo's "Perfect Retrieval" row)
  <system>    the context a retrieval system returns for the question
  +noise      as above, plus 9 random paragraphs from other questions (MeMo's
              noise test uses the retrieval depth, k = 9)

Scores:
  judged accuracy   an LLM judge decides whether the answer means the same as a
                    reference answer (MeMo used an LLM judge too)
  EM, F1            the standard MuSiQue/SQuAD exact match and word-overlap F1
  support found     share of the needed paragraphs present in the context
                    (only for configurations that save their context)

Comparing systems that use different answering models: report each score as a
share of that model's gold ceiling.

    python harness/musique/run_musique.py --config gold --model openai/gpt-oss-120b
    python harness/musique/run_musique.py --rejudge outputs/musique_100q.jsonl

A retrieval system plugs in by implementing retrieve(question) -> str in a
module passed as --system path/to/adapter.py. The CapsuleIndex adapter is not
in this repository (see the top-level README); its outputs are.
"""
import argparse
import concurrent.futures as cf
import importlib.util
import json
import os
import random
import re
import string
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
from common import _client  # noqa: E402  (the shared OpenRouter client)

SAMPLE = ROOT / "data" / "musique" / "sample_100.json"
JUDGE_MODEL = os.getenv("MUSIQUE_JUDGE_MODEL", "openai/gpt-4o-mini")
NOISE_K = 9

ANSWER_PROMPT = ("Answer the question using the context below. The answer may need facts from several passages. "
                 "Reply with only the answer: a name, number, date or short phrase.\n\n"
                 "CONTEXT\n{context}\n\nQUESTION: {question}\nANSWER:")
JUDGE_PROMPT = ("Question: {question}\nCorrect answer(s): {golds}\nPredicted answer: {pred}\n"
                "Is the predicted answer correct, meaning the same thing as a correct answer? Reply yes or no.")


def normalise(s):
    s = "".join(ch for ch in s.lower() if ch not in set(string.punctuation))
    return " ".join(re.sub(r"\b(a|an|the)\b", " ", s).split())


def f1(pred, gold):
    p, g = normalise(pred).split(), normalise(gold).split()
    n = sum((Counter(p) & Counter(g)).values())
    if not p or not g or n == 0:
        return 0.0
    precision, recall = n / len(p), n / len(g)
    return 2 * precision * recall / (precision + recall)


def golds_of(row):
    return [row["answer"]] + list(row.get("answer_aliases") or [])


def call(model, prompt, max_tokens):
    """One user message, temperature 0, as in the shipped runs. gpt-oss models
    ran with low reasoning effort."""
    extra = {"reasoning": {"effort": "low"}} if "gpt-oss" in model else None
    resp = _client.chat.completions.create(model=model, temperature=0, max_tokens=max_tokens,
                                           messages=[{"role": "user", "content": prompt}], extra_body=extra)
    return (resp.choices[0].message.content or "").strip()


def judge(question, golds, pred):
    out = call(JUDGE_MODEL, JUDGE_PROMPT.format(question=question, golds=" | ".join(golds), pred=pred), 3)
    return float(out.lower().startswith("y"))


def score(row, pred, context=None):
    golds = golds_of(row)
    support = [p for p in row["paragraphs"] if p["is_supporting"]]
    rec = {"id": row["id"], "hops": row["id"].split("_")[0], "question": row["question"], "gold": golds,
           "pred": pred, "em": float(any(normalise(pred) == normalise(g) for g in golds)),
           "f1": max(f1(pred, g) for g in golds), "judge": judge(row["question"], golds, pred)}
    if context is not None:
        rec["support_found"] = sum(1 for p in support if p["paragraph_text"][:80] in context) / len(support)
    return rec


def answer(model, question, context):
    return call(model, ANSWER_PROMPT.format(context=context[:60000], question=question),
                1500 if "gpt-oss" in model else 60)


def paragraphs_text(ps):
    return "\n\n".join(f"## {p['title']}\n{p['paragraph_text']}" for p in ps)


def run(config, model, system=None, noise=False, seed=7):
    rows = json.loads(SAMPLE.read_text(encoding="utf-8"))
    others = [p for r in rows for p in r["paragraphs"] if not p["is_supporting"]]
    rng = random.Random(seed)
    retrieve = None
    if system:
        spec = importlib.util.spec_from_file_location("adapter", system)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        retrieve = mod.retrieve

    def one(row):
        support = [p for p in row["paragraphs"] if p["is_supporting"]]
        context = paragraphs_text(support) if config == "gold" else retrieve(row["question"])
        if noise:
            titles = {p["title"] for p in support}
            extra = [p for p in rng.sample(others, 30) if p["title"] not in titles][:NOISE_K]
            context += "\n\n" + paragraphs_text(extra)
        rec = score(row, answer(model, row["question"], context), context)
        rec.update({"config": config + ("+noise" if noise else ""), "answer_model": model})
        return rec

    with cf.ThreadPoolExecutor(8) as ex:
        return list(ex.map(one, rows))


def summarise(recs):
    groups = defaultdict(list)
    for r in recs:
        groups[(r["config"], r["answer_model"])].append(r)
    for (config, model), xs in sorted(groups.items()):
        pct = lambda k, ys: 100 * sum(y.get(k, 0) for y in ys) / len(ys)
        found = f"  support found {pct('support_found', xs):.0f}%" if "support_found" in xs[0] else ""
        print(f"{config:34s} {model:30s} n={len(xs):3d}  accuracy {pct('judge', xs):5.1f}%  "
              f"EM {pct('em', xs):5.1f}  F1 {pct('f1', xs):5.1f}{found}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="gold", help="gold, or a name for the --system adapter's run")
    ap.add_argument("--model", default="openai/gpt-oss-120b")
    ap.add_argument("--system", help="path to a module defining retrieve(question) -> str")
    ap.add_argument("--noise", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "results" / "musique_run.jsonl"))
    ap.add_argument("--rejudge", help="re-score an outputs JSONL with your own judge (MUSIQUE_JUDGE_MODEL)")
    a = ap.parse_args()
    if a.rejudge:
        rows = {r["id"]: r for r in json.loads(SAMPLE.read_text(encoding="utf-8"))}
        recs = [json.loads(l) for l in open(a.rejudge, encoding="utf-8") if l.strip()]
        for r in recs:
            r["judge"] = judge(rows[r["id"]]["question"], golds_of(rows[r["id"]]), r["pred"])
        summarise(recs)
        return
    if a.config != "gold" and not a.system:
        ap.error("--system is required unless --config gold")
    recs = run(a.config, a.model, a.system, a.noise)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summarise(recs)


if __name__ == "__main__":
    main()
