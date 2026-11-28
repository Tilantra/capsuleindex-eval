# CapsuleIndex Evaluation

Public evaluation artifacts for **CapsuleIndex** on two benchmarks:

1. **Real-world multi-document QA, head-to-head** against the two best-known open-source
   agent-memory / knowledge-layer frameworks — [mem0](https://github.com/mem0ai/mem0) and
   [cognee](https://github.com/topoteretes/cognee) — 550 documents, 67 authored questions.
2. **MuSiQue, a public multi-step QA benchmark**, compared with the methods reported in
   [MeMo: Memory as a Model](https://arxiv.org/abs/2605.15156) (2026): keyword search,
   vector search, graph retrieval (HippoRAG2) and MeMo itself.
   [Jump to the MuSiQue results.](#second-benchmark-musique-compared-with-memo)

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

550-document corpus (6 gold docs + 544 distractors), 67 authored questions, every
system answered by the **same** model (DeepSeek V3.2 via OpenRouter) and scored by the
**same** LLM judge. Generation and judging are deterministic (temperature 0).

| System | Judge score (1–5) | Coverage@k (gold-doc recall) | Wrong docs pulled / query |
|---|---|---|---|
| **CapsuleIndex** | **3.59** | **0.81** | **2.81** |
| mem0 | 3.16 | 0.68 | 3.07 |
| cognee | 3.04 | 0.43 | 3.49 |

**CapsuleIndex beats both memory-layer incumbents on every aggregate metric** — higher
answer quality, higher gold-document retrieval accuracy, and the fewest wrong documents
pulled in per query. Where it matters most:

- **The incumbents' retrieval collapses on multi-document questions.** On cross-document
  questions CapsuleIndex covers **0.62** of the required documents; mem0 manages 0.36 and
  cognee 0.35 — and on architectural questions CapsuleIndex hits **0.90** vs 0.40–0.70.
  These are exactly the questions enterprises actually ask ("how does the spec's promise
  interact with the runbook's procedure?"), and they are precisely where entity-extraction
  (cognee) and memory-consolidation (mem0) lose the source material.
- **cognee retrieves the correct source document under half the time (0.43)** and brings the
  most wrong material with it (3.5 wrong docs/query). This is structural: it discards the
  source document after extracting an entity graph at ingest, so any fact the extractor
  didn't capture is unrecoverable at query time.
- **mem0 often names the right document while carrying too little of it to answer**
  (context recall 0.53) — it distills documents into consolidated memories, so the retrieved
  context is thin.

### RAGAS metrics (550 docs)

Measured with the RAGAS framework over the same run (`outputs/realworld_ragas_550doc.csv`):

| System | Context Precision | Context Recall | **Faithfulness** | Answer Relevancy |
|---|---|---|---|---|
| **CapsuleIndex** | **0.647** | **0.671** | **0.951** | **0.602** |
| cognee | 0.518 | 0.521 | 0.896 | 0.434 |
| mem0 | 0.642 | 0.532 | 0.865 | 0.468 |

**CapsuleIndex leads on faithfulness (0.951)** — its answers stay the most tightly grounded in
the retrieved context, hallucinating the least. This is a direct consequence of keeping
documents whole and versioned rather than compressing them into a lossy entity graph (cognee)
or consolidated memory (mem0): the model answers from real source text, so there is less for it
to invent. CapsuleIndex also leads both incumbents on context precision, context recall, and
answer relevancy.

Judge score and coverage@k are recomputable offline from `outputs/realworld_checkpoint_550doc.jsonl`.
The RAGAS metrics require live LLM calls, so they are reproduced (not recomputed byte-for-byte)
by running `harness/ragas_scoring.py` over the same checkpoint — see "Reproducing the numbers".

---

## Second benchmark: MuSiQue, compared with MeMo

On a 100-question sample of [MuSiQue](https://arxiv.org/abs/2108.00573), CapsuleIndex reached
**78–79% of the best achievable score** with two different answering models: on par with
**MeMo (77%)**, a 2026 method that trains a model to memorise the documents, and ahead of the
best retrieval method in the MeMo paper, **HippoRAG2 (67%)**. CapsuleIndex does this with no
training: new or changed documents are searchable once loaded, and every answer cites its
source.

Each answering model has a different ceiling: its score when handed only the paragraphs
MuSiQue marks as needed (MeMo's "Perfect Retrieval" row). Our answering models are stronger
than the paper's, so methods are compared by **share of their own ceiling**, not by raw
accuracy.

| Method | Answering model | Accuracy | Ceiling | **Share of ceiling** |
|---|---|---|---|---|
| **CapsuleIndex, split-and-search** | gpt-oss-120b | 65% | 82% | **79%** |
| **CapsuleIndex, split-and-search** | Qwen2.5-72B | 61% | 78% | **78%** |
| MeMo (paper) | Qwen2.5-32B | 48.3% | 62.8% | 77% |
| HippoRAG2, graph retrieval (paper) | Qwen2.5-32B | 42.2% | 62.8% | 67% |
| CapsuleIndex, single search | gpt-oss-120b | 55% | 82% | 67% |
| Vector search, NV-Embed-V2 (paper) | Qwen2.5-32B | 37.5% | 62.8% | 60% |
| CapsuleIndex, single search | Qwen2.5-72B | 35% | 78% | 45% |
| Keyword search, BM25 (paper) | Qwen2.5-32B | 20.0% | 62.8% | 32% |

**With irrelevant material mixed in** (9 random paragraphs from other questions added to what
the model reads, as in the paper's noise test), CapsuleIndex lost 1–2 points: 55% → 54%
(single search) and 65% → 63% (split-and-search), against MeMo's −1.8 and the retrieval
methods' −4.8 (vector) and −5.2 (HippoRAG2) in the paper.

**Split-and-search** breaks a question into single-fact steps and searches each one with the
earlier answers filled in. It raised the share of questions where every needed paragraph was
found from 65% to 89%, with the largest gain on three-step questions (46% → 64% accuracy).
With single search, accuracy was 90% when every needed paragraph was found and 39% when one
was missed: finding, not reading, was the limit.

| Question type | Questions | Needed paragraphs found (single → split) | Accuracy (single → split) |
|---|---|---|---|
| Two-step | 48 | 73% → 93% | 71% → 75% |
| Three-step | 39 | 64% → 87% | 46% → 64% |
| Four-step | 13 | 37% → 79% | 23% → 31% |

**Read these numbers with their limits:**

- **100 questions, one run each.** The margin is about ±5 points, so the 1–2 point lead
  over MeMo means *on par*, not *ahead*. The paper averaged three runs on its full set.
- **Smaller haystack.** The 1,199 paragraphs of these 100 questions, loaded as one shared
  collection; the paper's collection is larger, which makes its task somewhat harder.
- **Paper figures are the paper's**, not re-run here: MeMo Table 2 (accuracy) and Table 3
  (noise), MuSiQue, Qwen2.5-32B answering model. Qwen2.5-32B was not available through our
  model service, so we used Qwen2.5-72B and gpt-oss-120b.
- **Judge:** gpt-4o-mini decides whether an answer means the same as the reference (the paper
  used Gemini 2.5 Flash Lite). Exact match and F1 are reported too, and re-judging is one
  command (below).
- **Retrieved contexts were not saved** in this run: the outputs carry each answer, its
  scores, the context length and the share of needed paragraphs found, but not the
  context text, so *support found* cannot be recomputed offline. Accuracy can.

### What's in here for MuSiQue

```
data/musique/sample_100.json          the 100 questions with their 20 paragraphs each (CC BY 4.0)
harness/musique/fetch_sample.py       how the sample was taken
harness/musique/run_musique.py        answering, judging, EM/F1, noise and ceiling runs
outputs/musique_100q.jsonl            every answer from all 9 runs (900 records)
outputs/musique_summary_100q.csv      the table above, per run
```

The CapsuleIndex adapter and its split-and-search step are not included, as with the first
benchmark; their outputs are.

```bash
# re-score every shipped answer with your own judge model
MUSIQUE_JUDGE_MODEL=meta-llama/llama-3.3-70b-instruct python harness/musique/run_musique.py --rejudge outputs/musique_100q.jsonl
# reproduce a ceiling row
python harness/musique/run_musique.py --config gold --model openai/gpt-oss-120b
# run any retrieval system: a module with retrieve(question) -> str
python harness/musique/run_musique.py --config mysystem --system my_adapter.py --model openai/gpt-oss-120b [--noise]
```

---

## What's in here

```
data/
  questions.json          67 questions: id, type, expected_sources, hops, ground_truth
  docs/                   the 6 gold documents (synthetic engineering docs)
  distractors/            494 generic engineering distractors (exact files used)
  distractors_samedomain/ 50 harder same-product-domain distractors (exact files used)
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
    mem0_adapter.py       mem0 adapter
    cognee_adapter.py     cognee adapter
outputs/
  realworld_checkpoint_550doc.jsonl   raw per-question output for all 3 systems (incl. CapsuleIndex)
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

The corpus is **550 documents, of which only 6 contain answers.** The other 544 are
*distractors* — noise added on purpose. This is the whole point of the benchmark: with only
6 documents, any retriever looks perfect, because there's almost nothing to get wrong. The
real question — and the one enterprise document bases actually pose — is *can the system find
the right document when it's buried among thousands of similar-looking irrelevant ones?* So
we pad the corpus with distractors and measure whose accuracy survives.

**1. Gold documents — 6 files (`data/docs/`).** The only documents that hold answers.
Synthetic but realistic engineering docs for two features of a crypto-exchange product — a
**price-alert system** and a **wallet-withdrawal system** — each with a feature spec, an
engineering design, and an on-call runbook. Nothing proprietary.

**2. Generic distractors — 494 files (`data/distractors/`).** Engineering notes for
*completely unrelated* features (a payment webhook retrier, a search-indexing pipeline, an
auth-token rotator, …), written to share the gold docs' **engineering vocabulary** — SLA,
quota, cache, latency, escalation, Redis. In embedding space they look somewhat like the gold
docs. But they're an honestly *weak* test, and this benchmark measured why: a question about
"price alert delivery" still contains the phrase "price alert," and none of these 494 mention
price alerts — so a keyword or vector match can latch onto the product name and find the gold
doc anyway. Padding with these alone barely moved any system's score.

**3. Same-domain distractors — 50 files (`data/distractors_samedomain/`).** The hard ones,
added specifically to close that loophole. These are documents from the **same product space**
— they legitimately discuss alerts, wallets, withdrawals, INR payouts, notifications — but for
*different* features:

- *Portfolio digest notifications* — a scheduled daily push, **not** a price alert
- *Staking rewards crediting* — a wallet **credit** flow; shares the wallet store but is a
  completely different pipeline from **withdrawals**
- *INR deposit tracking* — the **opposite** flow from withdrawals
- *Referral INR payout*, *watchlist sync*, *price-feed ingestion*, …

Now the product vocabulary no longer uniquely identifies the gold doc — a wallet-withdrawal
question sits in a pile of documents that all say "wallet," "INR," "payout." The retriever has
to actually understand *which* document holds the answer, not just pattern-match on the domain.
Every number and mechanism in these is deliberately different from the gold docs, so **no
distractor ever accidentally contains a real answer.** (Adding these is what shrank the gap
between CapsuleIndex and a naive baseline — the more realistic the haystack, the more the
structure-aware retrieval matters.)

**The full 544-document distractor set is committed** (`data/distractors/`,
`data/distractors_samedomain/`) — these are the exact files used to produce the shipped
outputs, so the corpus is byte-reproducible without depending on a regeneration step matching
character-for-character. `harness/generate_distractors.py` and `harness/samedomain.py` document
how they were made and can recreate them from scratch, but the committed copies are the source
of truth.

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

The mem0 and cognee adapters are complete, so you can rebuild the incumbents' side of the
table from scratch and confirm the 3.16 / 3.04 judge and 0.68 / 0.43 coverage numbers
independently:

```bash
pip install -r requirements.txt
cp .env.example .env          # add your OPENROUTER_API_KEY
python harness/run_realworld.py --n-docs 550 --n-questions 67 --systems mem0,cognee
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
  both because they can disagree — a system can name the right document (helping the judge)
  while retrieving too little of it to actually ground the answer (low coverage), which is
  exactly the failure mode coverage@k exposes.

## License / contact

The MuSiQue sample in `data/musique/` is from MuSiQue (Trivedi et al., TACL 2022), released
under CC BY 4.0; see `data/musique/README.md`.

The synthetic documents and harness code in this repository are released for the purpose
of independent verification of the results above. CapsuleIndex is a proprietary system;
for access or questions, contact Tilantra.
