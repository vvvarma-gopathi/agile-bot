"""Text chunking + content hashing used by the embedding pipeline.

Pure python (no DB / chroma imports) so it is cheap to import in the API
process and easy to unit test.
"""
import hashlib
import re

MAX_CHUNK_CHARS = 600
OVERLAP_CHARS = 80

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hard_split(piece: str, max_chars: int) -> list[str]:
    """Split a single over-long sentence on whitespace boundaries."""
    parts, current = [], ""
    for word in piece.split():
        if len(word) > max_chars:  # un-breakable token, slice it
            if current:
                parts.append(current)
                current = ""
            parts.extend(word[i:i + max_chars] for i in range(0, len(word), max_chars))
            continue
        if current and len(current) + 1 + len(word) > max_chars:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        parts.append(current)
    return parts


def chunk_text(text: str, header: str = "", max_chars: int = MAX_CHUNK_CHARS,
               overlap: int = OVERLAP_CHARS) -> list[str]:
    """Sentence-aware chunking with a small overlap between chunks.

    `header` (e.g. "Project: Foo") is prepended to every chunk so each chunk is
    self-describing when retrieved on its own.
    """
    text = (text or "").strip()
    prefix = f"{header}\n" if header else ""
    budget = max(max_chars - len(prefix), 100)
    if not text:
        return [prefix.strip()] if prefix else []

    sentences = []
    for s in _SENTENCE_SPLIT.split(text):
        s = s.strip()
        if not s:
            continue
        sentences.extend(_hard_split(s, budget) if len(s) > budget else [s])

    chunks, current = [], []
    size = 0
    for sentence in sentences:
        add = len(sentence) + (1 if current else 0)
        if current and size + add > budget:
            chunks.append(" ".join(current))
            # carry trailing sentences as overlap
            carry, carried = [], 0
            for prev in reversed(current):
                if carried + len(prev) > overlap:
                    break
                carry.insert(0, prev)
                carried += len(prev) + 1
            current, size = carry, sum(len(c) + 1 for c in carry)
            add = len(sentence) + (1 if current else 0)
            if size + add > budget:  # overlap would overflow, drop it
                current, size = [], 0
                add = len(sentence)
        current.append(sentence)
        size += add
    if current:
        chunks.append(" ".join(current))
    return [f"{prefix}{c}" for c in chunks]
