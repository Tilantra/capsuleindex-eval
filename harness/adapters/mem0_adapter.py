"""mem0 adapter. mem0ai pulls openai>=1.90 (this project pins openai==1.78.0)
so it runs in an isolated venv (benchmarks/realworld/envs/mem0/) driven as a
PERSISTENT subprocess (envs/mem0/worker.py) over a file-based JSON protocol: the
worker process is started once and kept alive, so per-query retrieval doesn't pay
subprocess cold-start (import mem0 + load embedder + open Chroma). See
capsule_adapter.py's docstring for why isolation, not a poetry group, is
required (plan §13/§16 risk)."""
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

ENV_DIR = Path(__file__).resolve().parent.parent / "envs" / "mem0"
PYTHON = ENV_DIR / "Scripts" / "python.exe"
WORKER = ENV_DIR / "worker.py"
STORE_DIR = Path(__file__).resolve().parent.parent / "store" / "mem0"


class Mem0Adapter:
    name = "mem0"

    def __init__(self, user_id: str = "realworld_bench"):
        self.user_id = user_id
        # Distinct pool index from capsule's PageIndex-OSS workers (which use
        # 0..N-1) and from cognee's (index 2) -- so running all systems
        # concurrently (run_realworld.py) spreads them across different
        # OpenRouter keys instead of contending on one.
        self._api_key = openrouter_key_for(1)
        self._proc: subprocess.Popen | None = None
        self._job = STORE_DIR / "_job.json"
        self._result = STORE_DIR / "_result.json"
        self._stderr_path: Path | None = None
        self._stderr_file = None
        # mem0 itself has no doc-level registry (it's pure memory records), so
        # this sidecar is the only record of which doc names are already in
        # the store -- needed for the orchestrator's incremental-ingest diff.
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
        # stderr=PIPE with nothing draining it while the process is alive can fill
        # the OS pipe buffer and deadlock the child on write() (hit this for real
        # with cognee's much chattier logger -- see cognee_adapter.py). Redirect to
        # a file here too so mem0 can't hit the same latent bug under heavier logging.
        self._stderr_path = STORE_DIR / "_worker_stderr.log"
        self._stderr_file = open(self._stderr_path, "w", encoding="utf-8", errors="replace")
        env = os.environ.copy()
        env["OPENROUTER_API_KEY"] = self._api_key
        self._proc = subprocess.Popen(
            [str(PYTHON), str(WORKER), str(self._job), str(self._result),
             LLM["model"], str(STORE_DIR)],
            stdout=subprocess.DEVNULL, stderr=self._stderr_file, text=True, env=env,
        )

    def _run_job(self, job: dict, timeout: int = 1800) -> dict:
        self._ensure_worker()
        job = {**job, "user_id": self.user_id}
        if self._result.exists():
            self._result.unlink()
        tmp = self._job.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job), encoding="utf-8")
        os.replace(tmp, self._job)  # atomic: worker never reads a half-written job

        deadline = time.time() + timeout
        while not self._result.exists():
            if self._proc.poll() is not None:
                err = self._stderr_path.read_text(encoding="utf-8", errors="replace") \
                    if self._stderr_path.exists() else ""
                self._proc = None
                raise RuntimeError(f"mem0 worker died:\n{err[-3000:]}")
            if time.time() > deadline:
                raise TimeoutError("mem0 worker job timed out")
            time.sleep(0.05)
        res = json.loads(self._result.read_text(encoding="utf-8"))
        self._result.unlink()
        if "error" in res:
            raise RuntimeError(f"mem0 worker error: {res.get('error')}\n{res.get('trace', '')}")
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
        # store: mem0's Memory.add() consolidates each new doc against
        # whatever's already in the same Chroma collection, so this never
        # needs to resend previously-ingested docs.
        # Chunked into batches so no single worker job can exceed _run_job's
        # timeout on a large corpus (a one-shot 395-doc job blew the 30-min
        # cap), and the ingested-docs sidecar advances per batch, so a crashed
        # run resumes from the last completed batch instead of from zero.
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
            print(f"  [mem0] ingest batch {i // batch_size + 1}/{n_batches} done ({len(batch)} docs)")
        return IngestStats(system=self.name, n_docs=len(corpus), seconds=time.perf_counter() - t0,
                           extra={"worker_seconds": worker_seconds})

    async def retrieve(self, query: str, k: int = 6) -> list[str]:
        res = await asyncio.to_thread(self._run_job, {"action": "retrieve", "query": query, "k": k})
        return res.get("contexts") or [""]

    async def persist(self) -> None:
        pass  # mem0/chroma already persist to STORE_DIR on every call

    async def load(self) -> bool:
        if not (STORE_DIR / "chroma").exists():
            return False
        if self._ingested_path.exists():
            self._ingested = set(json.loads(self._ingested_path.read_text(encoding="utf-8")))
        return True

    async def ingested_names(self) -> set[str]:
        return self._ingested

    async def teardown(self) -> None:
        self.close()
        shutil.rmtree(STORE_DIR, ignore_errors=True)
