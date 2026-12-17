"""Knowledge base: markdown policy documents, hybrid retrieval, grounded snippets.

Documents carry front matter (id, version, lang, type) so every answer can cite
the version in force. Retrieval fuses BM25 (exact terms such as "InstaPay") with
a dense similarity (paraphrases, Tagalog vs English) using reciprocal rank fusion.

The dense part uses hashed character trigrams so the repo runs with no model
download. Set `embed_fn` to a real multilingual embedding (for example
sentence-transformers or Ollama embeddings) for better cross-language recall.
"""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

STOPWORDS = {"the", "is", "a", "an", "of", "to", "and", "or", "in", "on", "for", "my", "ko", "ang", "ng",
             "sa", "po", "na", "ba", "yung", "how", "much", "what", "ano", "magkano", "paano", "do", "i"}


@dataclass(frozen=True)
class Chunk:
    """One retrievable passage."""

    doc_id: str
    version: str
    lang: str
    text: str


def load_chunks(folder: Path) -> list[Chunk]:
    """Read markdown files with front matter; one chunk per non-heading line."""
    chunks: list[Chunk] = []
    for path in sorted(folder.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta: dict[str, str] = {}
        body = raw
        if raw.startswith("---"):
            head, body = raw.split("---", 2)[1:]
            meta = dict(line.split(":", 1) for line in head.strip().splitlines())
            meta = {k.strip(): v.strip() for k, v in meta.items()}
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                chunks.append(Chunk(meta.get("id", path.stem), meta.get("version", "?"), meta.get("lang", "en"), line))
    return chunks


def tokens(text: str) -> list[str]:
    """Lowercase word tokens without stopwords."""
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


def trigram_embed(text: str, dim: int = 512) -> np.ndarray:
    """Hashed character-trigram vector, L2-normalized. Stand-in for a real embedding."""
    v = np.zeros(dim)
    t = f"  {text.lower()}  "
    for i in range(len(t) - 2):
        v[zlib.crc32(t[i:i + 3].encode()) % dim] += 1
    return v / (np.linalg.norm(v) or 1.0)


def bm25_rank(query: str, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[int]:
    """Indices of docs ranked by BM25 score (score > 0 only)."""
    n = len(docs)
    avgdl = sum(map(len, docs)) / max(n, 1)
    df = Counter(w for d in docs for w in set(d))
    idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = sum(idf[w] * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avgdl))
                for w in tokens(query) if w in tf)
        scores.append((s, i))
    return [i for s, i in sorted(scores, reverse=True) if s > 0]


def rrf(*ranked: list[int], k: int = 60) -> list[int]:
    """Reciprocal rank fusion of several ranked index lists."""
    score: Counter[int] = Counter()
    for lst in ranked:
        for r, i in enumerate(lst, start=1):
            score[i] += 1 / (k + r)
    return [i for i, _ in score.most_common()]


def build_index(chunks: list[Chunk], embed_fn: Callable[[str], np.ndarray] = trigram_embed) -> dict:
    """Precompute token lists and embeddings."""
    return {"chunks": chunks, "toks": [tokens(c.text) for c in chunks],
            "mat": np.stack([embed_fn(c.text) for c in chunks]), "embed": embed_fn}


_CASHOUT_EXPLICIT = re.compile(
    r"(?i)\b(?:mag[- ]?|pa[- ]?)?cash[- ]?out\b|\bkunin\s+(?:ang|yung)\s+pera\b|\b(?:mag[- ]?)?labas\s+ng\s+pera\b"
)
_WITHDRAW_WORD = re.compile(r"(?i)\b(?:mag[- ]?|pa[- ]?)?withdraw\b")
_WITHDRAW_MONEY_CTX = re.compile(r"(?i)\b(?:mag[- ]?withdraw|pa[- ]?withdraw|pera|cash|money|funds?|wallet|php|pesos?|atm|outlet|bancnet)\b")
_WITHDRAW_RETRACT = re.compile(r"(?i)\b(?:request|dispute|application|complaint|claim|report|reklamo|ticket|case)\b")


def _expand_query(query: str) -> str:
    """Canonicalize colloquial cash-out aliases without rewriting withdraw-a-request/dispute queries."""
    if _CASHOUT_EXPLICIT.search(query):
        return f"{query} cash out withdraw partner outlet BancNet ATM"
    if _WITHDRAW_WORD.search(query) and _WITHDRAW_MONEY_CTX.search(query) and not _WITHDRAW_RETRACT.search(query):
        return f"{query} cash out withdraw partner outlet BancNet ATM"
    return query


_UNVERIFIED_TIER = re.compile(r"(?i)\b(?:basic|unverified|(?:not|hindi(?:\s+pa)?|di(?:\s+pa)?)\s+verified)\b")
_VERIFIED_TIER = re.compile(r"(?i)\b(?:fully\s+)?verified\b")


def _prefer_wallet_tier(query: str, ranked: list[Chunk]) -> list[Chunk]:
    """When a query names a wallet tier, rank that tier's passages ahead of the other tier.

    In both languages the basic-tier chunk mentions "unverified" / "hindi pa verified" and "Verify
    your account", which otherwise outscores the verified-tier chunk on BM25 and character trigrams.
    """
    if _UNVERIFIED_TIER.search(query):
        return sorted(ranked, key=lambda c: not bool(_UNVERIFIED_TIER.search(c.text)))
    if _VERIFIED_TIER.search(query):
        return sorted(ranked, key=lambda c: not (bool(_VERIFIED_TIER.search(c.text))
                                                 and not _UNVERIFIED_TIER.search(c.text)))
    return ranked


def search(index: dict, query: str, k: int = 3) -> list[Chunk]:
    """Hybrid search: BM25 + dense, fused with RRF."""
    expanded = _expand_query(query)
    sparse = bm25_rank(expanded, index["toks"])
    dense = list(np.argsort(-(index["mat"] @ index["embed"](expanded))))[:20]
    ranked = [index["chunks"][i] for i in rrf(sparse, [int(i) for i in dense])]
    ranked = _prefer_wallet_tier(query, ranked)
    if _is_retraction(query):
        # "Withdraw my dispute/request" means cancel it: never answer with cash-out steps.
        ranked = [c for c in ranked if not _CASHOUT_EXPLICIT.search(c.text)]
    return ranked[:k]


def _is_retraction(query: str) -> bool:
    """True when "withdraw" means retracting a request, dispute or complaint, not taking out money."""
    if _CASHOUT_EXPLICIT.search(query):
        return False
    # Decide by the object of the verb, not by topic words elsewhere in the sentence:
    # "withdraw my complaint about an ATM" retracts; "request to withdraw cash" takes out money.
    obj = _WITHDRAW_OBJECT.search(query)
    if obj and _MONEY_OBJECT.fullmatch(obj.group(1)):
        return False
    return bool(_WITHDRAW_THEN_NOUN.search(query))


# Words that make money the direct object of "withdraw" ("wallet" or "ATM" alone only name a topic).
_MONEY_OBJECT = re.compile(r"(?i)money|cash|pera|funds?|php|pesos?|₱?\d[\d,.]*")
_WITHDRAW_OBJECT = re.compile(
    r"(?i)\b(?:i-?|mag-?|pa-?)?withdraw\s+(?:(?:my|the|a|an|some|ang|yung|ng|ko|po)\s+)*(\S+?)[?.!,]?(?:\s|$)"
)


_WITHDRAW_THEN_NOUN = re.compile(
    r"(?i)\b(?:i-?|mag-?|pa-?)?withdraw\b(?:\s+\S+){0,4}?\s+(?:request|dispute|application|complaint|claim"
    r"|report|reklamo|ticket|case)\b"
)
