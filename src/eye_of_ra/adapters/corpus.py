"""Wikipedia document source (CC BY-SA 4.0 plain-text extracts) and the on-disk corpus format."""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx

from eye_of_ra.domain.corpus import CorpusChunk, SourceDocument

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_LICENSE = "CC-BY-SA-4.0"
WIKIPEDIA_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"


class WikipediaClient:
    def __init__(
        self, user_agent: str, delay_seconds: float = 0.5, client: httpx.Client | None = None
    ) -> None:
        self._client = client or httpx.Client(headers={"User-Agent": user_agent}, timeout=60.0)
        self._delay = delay_seconds

    def fetch_document(self, title: str) -> SourceDocument:
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "redirects": "1",
            "titles": title,
            "prop": "extracts|revisions",
            "explaintext": "1",
            "exsectionformat": "wiki",
            "rvprop": "ids",
        }
        response = self._client.get(WIKIPEDIA_API, params=params)
        time.sleep(self._delay)
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing"):
            raise ValueError(f"Wikipedia page not found: {title}")
        page = pages[0]
        resolved = str(page["title"])
        revision = int(page["revisions"][0]["revid"])
        slug = resolved.replace(" ", "_")
        return SourceDocument(
            title=resolved,
            doc_id=f"wiki:{resolved}@{revision}",
            revision_id=revision,
            url=f"https://en.wikipedia.org/w/index.php?title={slug}&oldid={revision}",
            text=str(page.get("extract", "")),
            license=WIKIPEDIA_LICENSE,
            attribution_text=(
                f"Wikipedia contributors, '{resolved}', Wikipedia, The Free Encyclopedia, "
                f"revision {revision}, CC BY-SA 4.0"
            ),
            retrieved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )


def write_corpus(
    directory: Path, chunks: Sequence[CorpusChunk], documents: Iterable[SourceDocument], slice_id: str
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "chunks.jsonl").open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")
    meta: dict[str, Any] = {
        "slice_id": slice_id,
        "license": WIKIPEDIA_LICENSE,
        "license_url": WIKIPEDIA_LICENSE_URL,
        "license_note": "Text excerpts from English Wikipedia under CC BY-SA 4.0; attribution per chunk; "
        "derived corpus artifacts carry share-alike obligations (D-Q15).",
        "documents": [
            {
                "title": document.title,
                "doc_id": document.doc_id,
                "revision_id": document.revision_id,
                "url": document.url,
                "retrieved_at": document.retrieved_at,
                "chunks": sum(1 for chunk in chunks if chunk.doc_id == document.doc_id),
            }
            for document in documents
        ],
        "chunk_count": len(chunks),
    }
    (directory / "corpus.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")


def read_corpus(directory: Path) -> list[CorpusChunk]:
    chunks: list[CorpusChunk] = []
    with (directory / "chunks.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                chunks.append(CorpusChunk(**json.loads(line)))
    return chunks
