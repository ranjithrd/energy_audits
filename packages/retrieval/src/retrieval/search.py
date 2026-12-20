"""The contract the Agent calls: search(query, exclude_cluster) -> ranked CaseChunks.

Hybrid retrieval: BM25 over the chunk text plus embedding similarity (fastembed, local), combined by
reciprocal rank fusion. Chunks whose cluster == exclude_cluster are dropped before ranking, which is
what keeps leave-one-cluster-out evaluation honest.
"""

import json
import re
from pathlib import Path

import numpy as np
from contracts import CaseChunk
from rank_bm25 import BM25Okapi

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
# Standard RRF constant: damps the influence of top ranks so neither ranker dominates.
RRF_K = 60
# Score boost for a case from the unit's own industry: enough to put a rice-mill boiler case above an
# equally good textile one for a rice mill, not enough to lift a weak match over a strong one.
PREFER_BONUS = 0.2
DEFAULT_INDEX = Path(__file__).resolve().parents[2] / "data" / "index"


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _embedder():
    from fastembed import TextEmbedding  # imported lazily: the model loads in a few seconds

    # fastembed's default cache is the OS temp folder, which macOS clears; keep the model across runs.
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=str(Path.home() / ".cache" / "fastembed"))


class Index:
    def __init__(self, chunks: list[CaseChunk], embeddings: np.ndarray | None) -> None:
        self.chunks = chunks
        self.embeddings = embeddings
        self._bm25 = BM25Okapi([_tokens(c.text) for c in chunks])
        self._embed_model = None

    @classmethod
    def build(cls, chunks: list[CaseChunk], embed: bool = True) -> "Index":
        embeddings = np.array(list(_embedder().embed([c.text for c in chunks]))) if embed else None
        return cls(chunks, embeddings)

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        (path / "chunks.jsonl").write_text("\n".join(c.model_dump_json() for c in self.chunks) + "\n")
        if self.embeddings is not None:
            np.save(path / "embeddings.npy", self.embeddings)

    @classmethod
    def load(cls, path: Path) -> "Index":
        chunks = [
            CaseChunk.model_validate(json.loads(line))
            for line in (path / "chunks.jsonl").read_text().splitlines()
        ]
        embeddings_path = path / "embeddings.npy"
        return cls(chunks, np.load(embeddings_path) if embeddings_path.exists() else None)

    def search(
        self,
        query: str,
        exclude_cluster: str | None = None,
        top_k: int = 5,
        family: str | None = None,
        source_type: str | None = None,
        prefer: str | None = None,
    ) -> list[CaseChunk]:
        allowed = [
            i
            for i, c in enumerate(self.chunks)
            if c.cluster != exclude_cluster
            and (family is None or c.technology == family)
            and (source_type is None or c.source_type == source_type)
        ]
        if not allowed:
            return []
        rankings = [self._rank(self._bm25.get_scores(_tokens(query)), allowed)]
        if self.embeddings is not None:
            if self._embed_model is None:
                self._embed_model = _embedder()
            query_vector = next(iter(self._embed_model.query_embed([query])))
            rankings.append(self._rank(self.embeddings @ query_vector, allowed))
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, i in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1 / (RRF_K + rank + 1)
        if prefer and (wanted := set(_tokens(prefer))):
            for i in fused:
                chunk = self.chunks[i]
                if wanted & set(_tokens(f"{chunk.cluster} {chunk.text}")):
                    fused[i] *= 1 + PREFER_BONUS
        best = sorted(fused, key=fused.get, reverse=True)[:top_k]
        return [self.chunks[i].model_copy(update={"score": round(fused[i], 5)}) for i in best]

    @staticmethod
    def _rank(scores, allowed: list[int]) -> list[int]:
        return sorted(allowed, key=lambda i: scores[i], reverse=True)


_default: Index | None = None


def build_index(chunks: list[CaseChunk], path: Path = DEFAULT_INDEX, embed: bool = True) -> Index:
    index = Index.build(chunks, embed=embed)
    index.save(path)
    return index


def search(
    query: str,
    exclude_cluster: str | None = None,
    top_k: int = 5,
    family: str | None = None,
    source_type: str | None = None,
    prefer: str | None = None,
) -> list[CaseChunk]:
    global _default
    if _default is None:
        _default = Index.load(DEFAULT_INDEX)
    return _default.search(query, exclude_cluster, top_k, family, source_type, prefer)
