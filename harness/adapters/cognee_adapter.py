"""cognee adapter. cognee forces openai 2.x, fastapi 0.139, bcrypt 5.0 (this
project pins openai==1.78.0, fastapi ^0.115, bcrypt<4.0) so it runs in an
isolated venv (benchmarks/realworld/envs/cognee/) driven as a PERSISTENT
subprocess over the same file-based JSON protocol as mem0_adapter.py -- the
worker is started once and kept alive so per-query retrieval doesn't pay
subprocess cold-start. See capsule_adapter.py's docstring for the isolation
rationale (plan §13/§16 risk)."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # realworld/

from base import Doc, IngestStats  # noqa: E402
from providers import LLM, openrouter_key_for  # noqa: E402

ENV_DIR = Path(__file__).resolve().parent.parent / "envs" / "cognee"
PYTHON = ENV_DIR / "Scripts" / "python.exe"
WORKER = ENV_DIR / "worker.py"
STORE_DIR = Path(__file__).resolve().parent.parent / "store" / "cognee"


class CogneeAdapter:
    name = "cognee"

    def __init__(self, dataset_name: str = "realworld_bench"):
        self.dataset_name = dataset_name
        # Distinct pool index from mem0 (index 1) and capsule's PageIndex-OSS
        # workers (0..N-1) -- see mem0_adapter.py's __init__ for why.
        self._api_key = openrouter_key_for(2)
        self._proc: subprocess.Popen | None = None
        self._job = STORE_DIR / "_job.json"
        self._result = STORE_DIR / "_result.json"
        self._stderr_path: Path | None = None
        self._stderr_file = None
        # cognee's own dataset has no exposed doc-name registry we can read
        # cheaply, so this sidecar is the record of what's already been added
        # -- needed for the orchestrator's incremental-ingest diff.
        self._ingested_path = STORE_DIR / "ingested_docs.json"
        self._ingested: set[str] = set()

    # ---- persistent worker lifecycle ----
    def _ensure_worker(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        STORE_DIR.mkdir(parents=True, exist_ok=True)
        for p in (self._job, self._result):
            if p.exists():
                p.unlink()
        # cognee's console logger writes to stderr and is very verbose (dozens of
        # lines/doc during cognify) -- stderr=PIPE with nothing draining it while
        # the process is alive fills the OS pipe buffer (~64KB) and the child
        # blocks on write(), hanging the whole worker. Redirect to a real file
        # instead so the OS never needs a reader on the other end.
        self._stderr_path = STORE_DIR / "_worker_stderr.log"
        self._stderr_file = open(self._stderr_path, "w", encoding="utf-8", errors="replace")
        env = os.environ.copy()
        env["OPENROUTER_API_KEY"] = self._api_key
        self._proc = subprocess.Popen(
            [str(PYTHON), str(WORKER), str(self._job), str(self._result),
             f"openai/{LLM['model']}", str(STORE_DIR)],
            stdout=subprocess.DEVNULL, stderr=self._stderr_file, text=True, env=env,
        )

    def _run_job(self, job: dict, timeout: int = 3600) -> dict:
        self._ensure_worker()
        job = {**job, "dataset_name": self.dataset_name}
        if self._result.exists():
            self._result.unlink()
        tmp = self._job.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job), encoding="utf-8")
        os.replace(tmp, self._job)

        deadline = time.time() + timeout
        while not self._result.exists():
            if self._proc.poll() is not None:
                err = self._stderr_path.read_text(encoding="utf-8", errors="replace") \
                    if self._stderr_path.exists() else ""
                self._proc = None
                raise RuntimeError(f"cognee worker died:\n{err[-3000:]}")
            if time.time() > deadline:
                raise TimeoutError("cognee worker job timed out")
            time.sleep(0.05)
        res = json.loads(self._result.read_text(encoding="utf-8"))
        self._result.unlink()
        if "error" in res:
            raise RuntimeError(f"cognee worker error: {res.get('error')}\n{res.get('trace', '')}")
        return res

    def close(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                tmp = self._job.with_suffix(".json.tmp")
                tmp.write_text(json.dumps({"action": "shutdown"}), encoding="utf-8")
                os.replace(tmp, self._job)
                self._proc.wait(timeout=10)
            except Exception:
                self._proc.terminate()
        self._proc = None
        if self._stderr_file is not None:
            try:
                self._stderr_file.close()
            except Exception:
                pass
            self._stderr_file = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    # ---- adapter interface ----
    async def ingest(self, corpus: list[Doc]) -> IngestStats:
        # Safe to call with just a delta corpus on top of an already-loaded
        # store: cognee.cognify() defaults to incremental_loading=True, which
        # skips data already processed for this dataset, so this never needs
        # to resend previously-ingested docs.
        # Chunked into batches so no single worker job can exceed _run_job's
        # timeout on a large corpus (mem0's one-shot 395-doc job blew its cap;
        # cognee's 395-doc job passed with little headroom), and the
        # ingested-docs sidecar advances per batch, so a crashed run resumes
        # from the last completed batch instead of from zero.
        t0 = time.perf_counter()
        batch_size = 50
        worker_seconds = 0.0
        n_batches = -(-len(corpus) // batch_size)
        for i in range(0, len(corpus), batch_size):
            batch = corpus[i:i + batch_size]
            payload = {"action": "ingest", "corpus": [{"name": d.name, "text": d.text} for d in batch]}
            res = await asyncio.to_thread(self._run_job, payload)
            worker_seconds += res.get("seconds") or 0.0
            self._ingested.update(d.name for d in batch)
            self._ingested_path.parent.mkdir(parents=True, exist_ok=True)
            self._ingested_path.write_text(json.dumps(sorted(self._ingested)), encoding="utf-8")
            print(f"  [cognee] ingest batch {i // batch_size + 1}/{n_batches} done ({len(batch)} docs)")
        return IngestStats(system=self.name, n_docs=len(corpus), seconds=time.perf_counter() - t0,
                           extra={"worker_seconds": worker_seconds})

    async def retrieve(self, query: str, k: int = 6) -> list[str]:
        res = await asyncio.to_thread(self._run_job, {"action": "retrieve", "query": query, "k": k})
        return res.get("contexts") or [""]

    async def persist(self) -> None:
        pass  # cognee's SQLite+LanceDB+Kuzu already persist to STORE_DIR on every call

    async def load(self) -> bool:
        if not (STORE_DIR / "system").exists():
            return False
        if self._ingested_path.exists():
            self._ingested = set(json.loads(self._ingested_path.read_text(encoding="utf-8")))
        return True

    async def ingested_names(self) -> set[str]:
        return self._ingested

    async def teardown(self) -> None:
        self.close()
        shutil.rmtree(STORE_DIR, ignore_errors=True)
