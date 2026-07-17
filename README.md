# CapsuleIndex Evaluation

Public evaluation artifacts for **CapsuleIndex**, benchmarked head-to-head against
[mem0](https://github.com/mem0ai/mem0), [cognee](https://github.com/topoteretes/cognee),
and a plain dense-vector RAG baseline on a real-world, multi-document QA task.

This repository exists so the numbers can be **independently verified**. It contains
the full question set with ground truth, the corpus (and the scripts that generate it),
the harness that runs the open-source competitors end-to-end, the LLM-judge and RAGAS
scoring code, and every system's raw per-question outputs — including CapsuleIndex's.

> **CapsuleIndex itself is proprietary and its engine code is not in this repo.** Its
> raw retrieval + answer outputs for all 67 questions *are* included
> (`outputs/realworld_checkpoint_550doc.jsonl`), so anyone can re-judge them with their
> own model and reproduce our reported scores without ever seeing a line of engine code.

---

## Headline results

550-document corpus (6 gold docs + 544 distractors), 67 authored questions, all four
systems answered by the **same** model (DeepSeek V3.2 via OpenRouter) and scored by the
**same** LLM judge. Generation and judging are deterministic (temperature 0).

| System | Judge score (1–5) | Coverage@k (gold-doc recall) | Wrong docs pulled / query |
|---|---|---|---|
| **CapsuleIndex** | 3.59 | **0.81** | **2.81** |
| Vector baseline | **3.87** | 0.79 | 2.82 |
| mem0 | 3.16 | 0.68 | 3.07 |
| cognee | 3.04 | 0.43 | 3.49 |

**How to read this honestly:**

- **CapsuleIndex has the highest gold-document retrieval accuracy (coverage@k 0.81)** of
  every system tested, and pulls the fewest wrong documents per query — the two metrics
  that matter for grounded, auditable answers. Its lead is largest on the hard question
  classes: **cross-document 0.62 vs cognee 0.35**, **architectural 0.90 vs 0.40–0.57**.
- **The plain vector baseline wins on raw judge score (3.87).** We are not hiding this.
  On this corpus most questions are answerable from a single well-retrieved chunk, which
  is exactly what a vector baseline is best at; a fluent model papers over partial
  retrieval on the easy majority. The competitive claim here is specifically **against
  memory/knowledge-graph frameworks (mem0, cognee)**, not "beats everything."
- **cognee retrieves the correct source document under half the time (0.43).** This is
  structural: it discards the source document after extracting an entity graph at ingest,
  so any fact the extractor didn't capture is unrecoverable at query time.

### RAGAS metrics (550 docs)

Measured with the RAGAS framework over the same run (`outputs/realworld_ragas_550doc.csv`):

| System | Context Precision | Context Recall | **Faithfulness** | Answer Relevancy |
|---|---|---|---|---|
| **CapsuleIndex** | 0.647 | 0.671 | **0.951** | 0.602 |
| Vector baseline | 0.761 | 0.736 | 0.912 | 0.651 |
| cognee | 0.518 | 0.521 | 0.896 | 0.434 |
| mem0 | 0.642 | 0.532 | 0.865 | 0.468 |

**CapsuleIndex has the highest faithfulness (0.951) of all four systems** — its answers stay
the most tightly grounded in the retrieved context, hallucinating the least. This is a direct
consequence of keeping documents whole and versioned rather than compressing them into a lossy
entity graph (cognee) or consolidated memory (mem0): the model answers from real source text,
so there is less for it to invent.

Judge score and coverage@k are recomputable offline from `outputs/realworld_checkpoint_550doc.jsonl`.
The RAGAS metrics require live LLM calls, so they are reproduced (not recomputed byte-for-byte)
by running `harness/ragas_scoring.py` over the same checkpoint — see "Reproducing the numbers".

---

## What's in here

```
data/
  questions.json          67 questions: id, type, expected_sources, hops, ground_truth
  docs/                   the 6 gold documents (synthetic engineering docs)
harness/
  run_realworld.py        orchestrator: ingest-once, answer all questions, score
  base.py                 the Adapter interface every system implements
  providers.py            the shared-model / shared-embedder parity layer
  common.py               shared LLM call, LLM judge, doc extraction, token counting
  corpus.py               assembles gold + distractors into the N-doc corpus
  generate_distractors.py generates the 494 generic engineering distractors
  samedomain.py           generates the 50 harder same-product-domain distractors
  ragas_scoring.py        RAGAS faithfulness / recall / precision scoring
  coverage_report.py      strict gold-document coverage@k (mechanical, no LLM)
  adapters/
    vector_adapter.py     dense-vector RAG baseline
    mem0_adapter.py       mem0 adapter
    cognee_adapter.py     cognee adapter
outputs/
  realworld_checkpoint_550doc.jsonl   raw per-question output for ALL 4 systems (incl. CapsuleIndex)
  realworld_quality_550doc.csv        per-question judge scores + latency + token counts
  realworld_coverage_550doc.csv       coverage@k by system and question type
  realworld_ragas_550doc.csv          RAGAS metrics (precision/recall/faithfulness/relevancy) by system
  realworld_ingest_550doc.csv         ingest time / cost per system
```

The CapsuleIndex adapter (`capsule_adapter.py`) is intentionally **not** included — that
is the proprietary engine. Its outputs are in the JSONL like every other system's.

---

## The question set

67 questions over 6 interlocking documents (two feature areas — a crypto-exchange
price-alert system and a wallet-withdrawal system — each with a feature spec, an
engineering design, and an on-call runbook). Every question carries `expected_sources`
(the gold documents that hold the answer) and a written `ground_truth`.

| Type | Count | What it tests |
|---|---|---|
| `single_hop` | 32 | answer sits in one document |
| `cross_document` | 14 | answer requires reconciling two documents |
| `sequential_hop` | 16 | answer requires following a reference from one doc to another |
| `architectural` | 5 | answer requires synthesizing across the whole feature area |
| **total** | **67** | 32 one-hop, 29 two-hop, 6 three-hop |

Publishing the full set (rather than a curated sample) is deliberate: it lets a skeptic
check for themselves that the questions aren't cherry-picked softballs, and that the
harder multi-hop classes — where CapsuleIndex's lead is largest — are genuinely hard.

## The corpus

- **6 gold documents** (`data/docs/`) — synthetic but realistic engineering docs. Nothing
  proprietary; these are the only documents that contain answers.
- **494 generic distractors** — engineering notes for *unrelated* features that share the
  gold docs' engineering vocabulary (SLA, quota, cache, escalation). Regenerated
  deterministically by `harness/generate_distractors.py`.
- **50 same-domain distractors** — the hard ones: they legitimately discuss alerts,
  wallets, withdrawals, INR payouts and notifications, but for *different* features, so
  they compete on product vocabulary without holding any gold answer. Generated by
  `harness/samedomain.py`.

Only the 6 gold docs are shipped as files; the 544 distractors are regenerated on demand
so the repo stays small and the corpus stays byte-reproducible.

---

## Reproducing the numbers

### Option A — re-judge the outputs (no re-run needed)

You can verify every reported score without running any system, using only the raw
outputs and your own judge model:

```bash
pip install -r requirements.txt
# each line of the JSONL has: system, question, answer, contexts, ground_truth, judge_score
python -c "import json,collections; \
rows=[json.loads(l) for l in open('outputs/realworld_checkpoint_550doc.jsonl',encoding='utf-8') if l.strip()]; \
b=collections.defaultdict(list); [b[r['system']].append(r['judge_score']) for r in rows]; \
print({s:round(sum(v)/len(v),3) for s,v in b.items()})"
```

Swap in your own judge (re-score `answer` against `ground_truth`) to confirm the scores
are not an artifact of our judge choice. Coverage@k is fully mechanical (`expected_sources`
vs the documents cited in each answer's `contexts`) — `harness/coverage_report.py` computes it.

**RAGAS metrics** (context precision/recall, faithfulness, answer relevancy) as measured on
this run are shipped in `outputs/realworld_ragas_550doc.csv` (and tabulated above). Unlike the
judge score and coverage@k, they require live LLM calls, so they cannot be recomputed
byte-for-byte offline from the JSONL — instead they are **reproduced** (modulo run-to-run LLM
variance) via `harness/ragas_scoring.py`, which takes exactly the
`{question, answer, contexts, ground_truth}` records already in the checkpoint:

```python
import json
from harness import ragas_scoring   # needs OPENROUTER_API_KEY set
rows = [json.loads(l) for l in open("outputs/realworld_checkpoint_550doc.jsonl", encoding="utf-8") if l.strip()]
by_system = {}
for r in rows:
    by_system.setdefault(r["system"], []).append(
        {"question": r["question"], "answer": r["answer"],
         "contexts": r["contexts"], "ground_truth": r["ground_truth"]})
for name, recs in by_system.items():
    print(name, ragas_scoring.score_records(recs))
```

Because RAGAS judges three of its four metrics with an LLM, expect run-to-run variance and
some API cost; the retrieval-quality story is carried primarily by the deterministic
coverage@k metric above.

### Option B — re-run the open-source competitors end-to-end

The mem0, cognee, and vector adapters are complete, so you can rebuild their side of the
table from scratch and confirm the 3.16 / 3.04 / 0.68 / 0.43 numbers independently:

```bash
pip install -r requirements.txt
cp .env.example .env          # add your OPENROUTER_API_KEY
python harness/run_realworld.py --n-docs 550 --n-questions 67 --systems vector,mem0,cognee
```

(mem0 and cognee each need their own extra dependencies and a running store; see their
upstream projects. CapsuleIndex cannot be re-run here — its engine is not included — but
its outputs are in the JSONL for re-judging as in Option A.)

---

## Method notes

- **Shared everything that isn't the thing under test.** Every system's *retrieval* output
  is answered and judged by the same DeepSeek V3.2 model with the same prompt and the same
  ~3k-token context budget (`harness/run_realworld.py`, `providers.py`). Only the retrieval
  step differs between systems. Ingestion pipelines may use their own internal LLM calls —
  that's part of what's being measured.
- **Deterministic decoding (temperature 0)** for both generation and judging, so a rerun
  doesn't reshuffle which questions pass. This also matches the public Mem0/Zep LoCoMo eval
  setup, keeping baselines comparable.
- **Two complementary metrics.** The LLM judge scores answer quality (1–5); coverage@k is a
  mechanical gold-document recall that a fluent-but-partial answer cannot inflate. We report
  both because they can disagree — and where they do (vector's high judge score vs its lower
  cross-document coverage) is exactly the interesting part.

## License / contact

The synthetic documents and harness code in this repository are released for the purpose
of independent verification of the results above. CapsuleIndex is a proprietary system;
for access or questions, contact Tilantra.
