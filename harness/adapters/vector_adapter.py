"""Vector baseline: MiniLM dense top-k, in-memory index persisted to a local
.npz + pickle pair. Reuses the chunking approach from scale_real.FlatIndex."""
from __future__ import annotations

import pickle
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # realworld/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # benchmarks/

from base import Doc, IngestStats  # noqa: E402
from common import _enc  # noqa: E402

STORE_DIR = Path(__file__).resolve().parent.parent / "store" / "vector"


def _chunks_of(text: str, size: int = 300, overlap: int = 40):
    toks = _enc.encode(text)
    if not toks:
        return [text]
    out, i = [], 0
    while i < len(toks):
        out.append(_enc.decode(toks[i:i + size]))
        i += size - overlap
    return out


class VectorAdapter:
    name = "vector"

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self._model_name = model_name
        self._model = None
        self.chunk_doc: list[str] = []
        self.chunk_text: list[str] = []
        self.mat = None

    def _embedder(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self._model_name)
        return self._model

    async def ingest(self, corpus: list[Doc]) -> IngestStats:
        # Appends to any already-loaded state instead of overwriting, so this
        # can be called with just a delta corpus (see run_realworld.py's
        # incremental-ingest path) on top of a previously persisted index.
        t0 = time.perf_counter()
        new_doc, new_text = [], []
        for d in corpus:
            for ch in _chunks_of(d.text):
                new_doc.append(d.name)
                new_text.append(ch)
        import numpy as np
        embs = self._embedder().encode(new_text, normalize_embeddings=True, show_progress_bar=False)
        new_mat = np.array(embs, dtype="float32")
        self.chunk_doc.extend(new_doc)
        self.chunk_text.extend(new_text)
        self.mat = new_mat if self.mat is None else np.vstack([self.mat, new_mat])
        dt = time.perf_counter() - t0
        return IngestStats(
            system=self.name, n_docs=len(corpus), seconds=dt,
            extra={"n_chunks": len(new_text)},
        )

    async def retrieve(self, query: str, k: int = 6) -> list[str]:
        import numpy as np
        q = self._embedder().encode([query], normalize_embeddings=True, show_progress_bar=False)[0]
        sims = self.mat @ q
        idx = np.argsort(sims)[::-1][:k]
        return [f"[{self.chunk_doc[i]}]\n{self.chunk_text[i]}" for i in idx]

    async def persist(self) -> None:
        STORE_DIR.mkdir(parents=True, exist_ok=True)
        import numpy as np
        np.save(STORE_DIR / "mat.npy", self.mat)
        with open(STORE_DIR / "chunks.pkl", "wb") as f:
            pickle.dump({"chunk_doc": self.chunk_doc, "chunk_text": self.chunk_text}, f)

    async def load(self) -> bool:
        mat_p, chunks_p = STORE_DIR / "mat.npy", STORE_DIR / "chunks.pkl"
        if not (mat_p.exists() and chunks_p.exists()):
            return False
        import numpy as np
        self.mat = np.load(mat_p)
        with open(chunks_p, "rb") as f:
            d = pickle.load(f)
        self.chunk_doc, self.chunk_text = d["chunk_doc"], d["chunk_text"]
        return True

    async def ingested_names(self) -> set[str]:
        return set(self.chunk_doc)

    async def teardown(self) -> None:
        pass
