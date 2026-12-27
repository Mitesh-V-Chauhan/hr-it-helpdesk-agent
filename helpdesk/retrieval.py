"""Policy search: one chunk per policy section, dense and BM25 vectors fused by Qdrant."""

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from .config import settings
from .guardrails import looks_like_injection

COLLECTION = "policies"
MAX_WORDS = 180


@dataclass(frozen=True)
class Chunk:
    policy_id: str
    policy: str
    section: str
    text: str

    @property
    def searchable(self) -> str:
        # The policy and section names carry words the body often leaves out.
        return f"{self.policy}. {self.section}. {self.text}"


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    similarity: float  # cosine similarity of the dense vectors, 0 if only BM25 found it


def split_policy(path: Path) -> list[Chunk]:
    """Split on headings. Policies are written so that a section answers one topic."""
    text = path.read_text(encoding="utf-8")
    title = re.search(r"^# (.+)$", text, re.MULTILINE)
    policy_id = re.search(r"^Policy ID: (\S+)", text, re.MULTILINE)
    if not title or not policy_id:
        raise ValueError(f"{path.name} needs a '# Title' line and a 'Policy ID:' line")
    chunks = []
    for part in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        section, _, body = part.partition("\n")
        for piece in _split_long(body.strip()):
            chunks.append(Chunk(policy_id[1], title[1], section.strip(), piece))
    return chunks


def _split_long(body: str) -> list[str]:
    """Cut a long section at sentence ends, repeating one sentence so no rule loses its context."""
    pieces, current = [], []
    for sentence in re.split(r"(?<=[.!?])\s+", body):
        if current and sum(len(s.split()) for s in [*current, sentence]) > MAX_WORDS:
            pieces.append(" ".join(current))
            current = current[-1:]
        current.append(sentence)
    return [*pieces, " ".join(current)] if current else pieces


class PolicyIndex:
    def __init__(self) -> None:
        cache = str(settings.models_dir)
        self._dense = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=cache)
        self._sparse = SparseTextEmbedding("Qdrant/bm25", cache_dir=cache)
        self._client = (
            QdrantClient(url=settings.qdrant_url)
            if settings.qdrant_url
            else QdrantClient(":memory:")
        )

    def build(self, folder: Path = settings.policies_dir) -> int:
        """Rebuild the collection, so edited and deleted policies never leave stale chunks."""
        chunks = [c for path in sorted(folder.glob("*.md")) for c in split_policy(path)]
        # A policy file is input too: text that tries to instruct the model is left out.
        chunks = [c for c in chunks if not looks_like_injection(c.text)]
        texts = [c.searchable for c in chunks]
        dense = list(self._dense.embed(texts))
        sparse = list(self._sparse.embed(texts))
        if self._client.collection_exists(COLLECTION):
            self._client.delete_collection(COLLECTION)
        self._client.create_collection(
            COLLECTION,
            vectors_config={
                "dense": models.VectorParams(size=len(dense[0]), distance=models.Distance.COSINE)
            },
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        self._client.upsert(
            COLLECTION,
            [
                models.PointStruct(
                    id=i,
                    vector={
                        "dense": dense[i].tolist(),
                        "bm25": models.SparseVector(**sparse[i].as_object()),
                    },
                    payload=asdict(chunk),
                )
                for i, chunk in enumerate(chunks)
            ],
        )
        return len(chunks)

    def search(self, query: str, limit: int = 4, mode: str = "hybrid") -> list[Hit]:
        dense = next(iter(self._dense.query_embed(query))).tolist()
        sparse = models.SparseVector(**next(iter(self._sparse.query_embed(query))).as_object())
        by_meaning = self._client.query_points(COLLECTION, query=dense, using="dense", limit=20)
        similarity = {p.id: p.score for p in by_meaning.points}
        if mode == "dense":
            points = by_meaning.points[:limit]
        elif mode == "bm25":
            points = self._client.query_points(
                COLLECTION, query=sparse, using="bm25", limit=limit
            ).points
        else:
            points = self._client.query_points(
                COLLECTION,
                prefetch=[
                    models.Prefetch(query=dense, using="dense", limit=20),
                    models.Prefetch(query=sparse, using="bm25", limit=20),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=limit,
            ).points
        return [Hit(Chunk(**p.payload), similarity.get(p.id, 0.0)) for p in points]
