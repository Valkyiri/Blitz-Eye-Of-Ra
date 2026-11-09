"""Text source adapters and the on-disk corpus format.

Sources (data/corpus/CORPUS_PROTOCOL.md): MediaWiki wikis (English Wikipedia and Wikivoyage, plain-text
extracts pinned to a revision; the wiki's own ``rightsinfo`` declaration decides the license and is classified
through the domain license table, failing closed on anything unmapped) and Wikidata entities (CC0 structured
data rendered as attributed sentences plus multilingual aliases). Requests are serial, identified by the
project's User-Agent and rate limited (Wikimedia API etiquette). Every fetched text is data: it is stored,
chunked and quoted, never interpreted.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, Final

import httpx

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.claims import Claim, Conflict
from eye_of_ra.domain.corpus import (
    CorpusChunk,
    SourceDocument,
    SourceIneligibleError,
    SourceKind,
    SourceScope,
    SourceSpec,
    SourceUnavailableError,
)
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.urls import normalize_url

WIKIPEDIA_LICENSE: Final = "CC-BY-SA-4.0"
WIKIPEDIA_LICENSE_URL: Final = "https://creativecommons.org/licenses/by-sa/4.0/"
WIKIDATA_LICENSE: Final = "CC0-1.0"
WIKIDATA_LICENSE_URL: Final = "https://creativecommons.org/publicdomain/zero/1.0/"
HOSTS: Final = {SourceKind.WIKIPEDIA: "en.wikipedia.org", SourceKind.WIKIVOYAGE: "en.wikivoyage.org"}
PUBLISHERS: Final = {
    SourceKind.WIKIPEDIA: "Wikipedia",
    SourceKind.WIKIVOYAGE: "Wikivoyage",
    SourceKind.WIKIDATA: "Wikidata",
}
WIKIDATA_HOST: Final = "www.wikidata.org"
# Documented Creative Commons deed URLs -> the exact term the protocol's license table recognises. Anything
# else a wiki declares is unmapped and therefore ineligible (fail closed).
_LICENSE_TERMS_BY_URL: Final = {
    "https://creativecommons.org/licenses/by-sa/4.0/": "CC BY-SA 4.0",
    "https://creativecommons.org/licenses/by-sa/3.0/": "CC BY-SA 3.0",
    "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
}
_WIKIDATA_RIGHTS_MARKER: Final = "cc0"
_UNIT_LABELS: Final = {"Q11573": "metres", "Q174728": "centimetres", "Q828224": "kilometres", "Q3710": "feet"}
_CENTURY: Final = 7
_DECADE: Final = 8
_YEAR: Final = 9
_MILLENNIUM: Final = 6
_MAX_TEXT_CHARS: Final = 20_000
_REQUIRED_CHUNK_KEYS: Final = frozenset(
    {"chunk_id", "doc_id", "landmark_id", "position", "text", "source_url", "license", "attribution_text"}
)
_OPTIONAL_CHUNK_KEYS: Final = frozenset({"lang", "section", "scope", "kind"})
CHUNKS_FILE: Final = "chunks.jsonl"
META_FILE: Final = "corpus.json"
ALIASES_FILE: Final = "aliases.json"


class CorpusError(ValueError):
    """The on-disk corpus is missing, corrupt or carries inadmissible provenance; nothing is loaded."""


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class MediaWikiTextClient:
    """Plain-text article extracts from one MediaWiki host, revision-pinned, licensed by the host's own
    rights declaration."""

    def __init__(
        self,
        kind: SourceKind,
        user_agent: str,
        delay_seconds: float = 0.6,
        client: httpx.Client | None = None,
        license_table: LicenseTable | None = None,
    ) -> None:
        if kind not in HOSTS:
            raise ValueError(f"{kind.value} is not a MediaWiki text source")
        self._kind = kind
        self._host = HOSTS[kind]
        self._api = f"https://{self._host}/w/api.php"
        self._client = client or httpx.Client(headers={"User-Agent": user_agent}, timeout=60.0)
        self._delay = delay_seconds
        self._table = license_table or LicenseTable()
        self._rights: tuple[str, str, str] | None = None

    def fetch(self, source: SourceSpec) -> SourceDocument:
        if source.kind is not self._kind:
            raise ValueError(f"client for {self._kind.value} cannot fetch {source.kind.value}")
        license_id, license_url, license_term = self._license()
        page = self._page(source.locator)
        resolved = str(page["title"])
        revision = int(page["revisions"][0]["revid"])
        text = str(page.get("extract") or "")
        if not text.strip():
            raise SourceUnavailableError(f"{self._host}: page {resolved!r} has no plain-text extract")
        slug = resolved.replace(" ", "_")
        publisher = PUBLISHERS[self._kind]
        return SourceDocument(
            title=resolved,
            doc_id=f"{self._doc_prefix()}:{resolved}@{revision}",
            revision_id=revision,
            url=normalize_url(f"https://{self._host}/w/index.php?title={slug}&oldid={revision}"),
            text=text,
            license=license_id,
            attribution_text=(
                f"{publisher} contributors, '{resolved}', {publisher}, revision {revision}, {license_term}"
            ),
            retrieved_at=_utc_now(),
            publisher=publisher,
            license_url=license_url,
            kind=self._kind,
        )

    def current_revision(self, title: str) -> int:
        """Latest revision id of a page (freshness check); raises ``SourceUnavailableError`` if missing."""
        return int(self._page(title, extract=False)["revisions"][0]["revid"])

    def _doc_prefix(self) -> str:
        return "wiki" if self._kind is SourceKind.WIKIPEDIA else self._kind.value

    def _license(self) -> tuple[str, str, str]:
        """(license id, canonical license URL, human-readable term) from the wiki's rights declaration."""
        if self._rights is None:
            data = self._get({"action": "query", "meta": "siteinfo", "siprop": "rightsinfo"})
            rights = data.get("query", {}).get("rightsinfo", {})
            declared = normalize_url(str(rights.get("url", ""))) if rights.get("url") else ""
            canonical = declared.split("deed.")[0] if declared else ""
            term = _LICENSE_TERMS_BY_URL.get(canonical)
            if term is None:
                raise SourceIneligibleError(
                    f"{self._host} declares license {rights.get('text')!r} ({declared!r}); not in the table"
                )
            decision = self._table.classify(term)
            if not decision.admissible or decision.license is None:
                raise SourceIneligibleError(f"{self._host}: license {term!r} is not admissible")
            self._rights = (decision.license, canonical, term)
        return self._rights

    def _page(self, title: str, *, extract: bool = True) -> dict[str, Any]:
        params: dict[str, str] = {
            "action": "query",
            "redirects": "1",
            "titles": title,
            "prop": "extracts|revisions" if extract else "revisions",
            "rvprop": "ids",
        }
        if extract:
            params.update({"explaintext": "1", "exsectionformat": "wiki"})
        data = self._get(params)
        pages = data.get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing") or not pages[0].get("revisions"):
            raise SourceUnavailableError(f"{self._host}: page not found: {title}")
        page: dict[str, Any] = pages[0]
        return page

    def _get(self, params: Mapping[str, str]) -> dict[str, Any]:
        query = {**params, "format": "json", "formatversion": "2"}
        try:
            response = self._client.get(self._api, params=query)
            time.sleep(self._delay)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailableError(f"{self._host}: {type(exc).__name__}: {exc}") from exc
        if not isinstance(data, dict):
            raise SourceUnavailableError(f"{self._host}: unexpected API response")
        return data


class WikidataClient:
    """One entity's labels, aliases, description and a fixed set of checkable statements, rendered as
    attributed sentences (CC0 structured data), plus the entity's aliases for the alias table."""

    PROPERTIES: Final = {
        "P625": "the coordinates of {label} ({qid}) as {value}",
        "P571": "the inception of {label} ({qid}) as {value}",
        "P2048": "the height of {label} ({qid}) as {value}",
        "P2043": "the length of {label} ({qid}) as {value}",
        "P2049": "the width of {label} ({qid}) as {value}",
        "P131": "that {label} ({qid}) is located in {value}",
        "P88": "that {label} ({qid}) was commissioned by {value}",
        "P1435": "the heritage status of {label} ({qid}) as {value}",
    }

    def __init__(
        self, user_agent: str, delay_seconds: float = 0.6, client: httpx.Client | None = None
    ) -> None:
        self._api = f"https://{WIKIDATA_HOST}/w/api.php"
        self._client = client or httpx.Client(headers={"User-Agent": user_agent}, timeout=60.0)
        self._delay = delay_seconds
        self._rights_checked = False

    def fetch(self, source: SourceSpec) -> SourceDocument:
        if source.kind is not SourceKind.WIKIDATA:
            raise ValueError("WikidataClient only fetches wikidata sources")
        self._check_rights()
        entity = self._entity(source.locator)
        qid = str(entity["id"])
        revision = int(entity["lastrevid"])
        label = _value(entity.get("labels", {}), "en") or qid
        description = _value(entity.get("descriptions", {}), "en")
        claims: dict[str, Any] = entity.get("claims", {})
        referenced = sorted(_referenced_items(claims))
        labels = self._labels(referenced) if referenced else {}
        sentences = [
            f"Wikidata item {qid} is labelled '{label}'"
            + (f" and described as '{description}'." if description else ".")
        ]
        sentences.extend(_render_claims(qid, label, claims, labels))
        aliases: list[tuple[str, str]] = []
        for lang in ("en", "ar"):
            value = _value(entity.get("labels", {}), lang)
            if value:
                aliases.append((value, lang))
            aliases.extend((item["value"], lang) for item in entity.get("aliases", {}).get(lang, []))
        return SourceDocument(
            title=label,
            doc_id=f"wikidata:{qid}@{revision}",
            revision_id=revision,
            url=normalize_url(f"https://{WIKIDATA_HOST}/w/index.php?title={qid}&oldid={revision}"),
            text=" ".join(sentences),
            license=WIKIDATA_LICENSE,
            attribution_text=(
                f"Wikidata contributors, '{label}' ({qid}), Wikidata, revision {revision}, CC0 1.0"
            ),
            retrieved_at=_utc_now(),
            publisher=PUBLISHERS[SourceKind.WIKIDATA],
            license_url=WIKIDATA_LICENSE_URL,
            kind=SourceKind.WIKIDATA,
            aliases=tuple(aliases),
        )

    def _check_rights(self) -> None:
        if self._rights_checked:
            return
        data = self._get({"action": "query", "meta": "siteinfo", "siprop": "rightsinfo"})
        text = str(data.get("query", {}).get("rightsinfo", {}).get("text", ""))
        if _WIKIDATA_RIGHTS_MARKER not in text.casefold():
            raise SourceIneligibleError(f"{WIKIDATA_HOST} rights declaration does not mention CC0: {text!r}")
        self._rights_checked = True

    def _entity(self, qid: str) -> dict[str, Any]:
        data = self._get(
            {
                "action": "wbgetentities",
                "ids": qid,
                "props": "labels|aliases|descriptions|claims|info",
                "languages": "en|ar",
            }
        )
        entity = data.get("entities", {}).get(qid)
        if not isinstance(entity, dict) or "missing" in entity or "lastrevid" not in entity:
            raise SourceUnavailableError(f"{WIKIDATA_HOST}: entity not found: {qid}")
        return entity

    def _labels(self, qids: Sequence[str]) -> dict[str, str]:
        data = self._get(
            {"action": "wbgetentities", "ids": "|".join(qids), "props": "labels", "languages": "en"}
        )
        return {
            qid: _value(entity.get("labels", {}), "en") or qid
            for qid, entity in data.get("entities", {}).items()
            if isinstance(entity, dict)
        }

    def _get(self, params: Mapping[str, str]) -> dict[str, Any]:
        query = {**params, "format": "json", "formatversion": "2"}
        try:
            response = self._client.get(self._api, params=query)
            time.sleep(self._delay)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailableError(f"{WIKIDATA_HOST}: {type(exc).__name__}: {exc}") from exc
        if not isinstance(data, dict):
            raise SourceUnavailableError(f"{WIKIDATA_HOST}: unexpected API response")
        return data


def _value(labels: Mapping[str, Any], lang: str) -> str:
    entry = labels.get(lang)
    return str(entry["value"]) if isinstance(entry, dict) and entry.get("value") else ""


def _referenced_items(claims: Mapping[str, Any]) -> set[str]:
    items: set[str] = set()
    for pid in WikidataClient.PROPERTIES:
        for statement in claims.get(pid, []):
            value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(value, dict):
                if "id" in value:
                    items.add(str(value["id"]))
                unit = str(value.get("unit", ""))
                if unit.startswith("http") and unit.rsplit("/", 1)[-1] not in _UNIT_LABELS:
                    items.add(unit.rsplit("/", 1)[-1])
    return items


def _render_claims(qid: str, label: str, claims: Mapping[str, Any], labels: Mapping[str, str]) -> list[str]:
    sentences: list[str] = []
    for pid, template in WikidataClient.PROPERTIES.items():
        rendered = [
            text
            for statement in claims.get(pid, [])
            if (text := _render_value(statement.get("mainsnak", {}).get("datavalue", {}), labels))
        ]
        if rendered:
            value = " and ".join(rendered)
            sentences.append("Wikidata records " + template.format(label=label, qid=qid, value=value) + ".")
    return sentences


def _render_value(datavalue: Mapping[str, Any], labels: Mapping[str, str]) -> str:
    kind = datavalue.get("type")
    value = datavalue.get("value")
    if kind == "wikibase-entityid" and isinstance(value, dict):
        return labels.get(str(value.get("id")), str(value.get("id")))
    if kind == "globecoordinate" and isinstance(value, dict):
        return f"{float(value['latitude']):.5f}, {float(value['longitude']):.5f}"
    if kind == "quantity" and isinstance(value, dict):
        amount = str(value.get("amount", "")).lstrip("+")
        unit_id = str(value.get("unit", "")).rsplit("/", 1)[-1]
        unit = _UNIT_LABELS.get(unit_id) or labels.get(unit_id, "")
        return f"{amount} {unit}".strip()
    if kind == "time" and isinstance(value, dict):
        return _render_time(str(value.get("time", "")), int(value.get("precision", _YEAR)))
    return ""


def _render_time(stamp: str, precision: int) -> str:
    sign = -1 if stamp.startswith("-") else 1
    try:
        year = int(stamp.lstrip("+-").split("-", 1)[0])
    except ValueError:
        return ""
    if year == 0:
        return ""
    era = " BCE" if sign < 0 else ""
    if precision >= _YEAR:
        return f"{year}{era}"
    if precision == _DECADE:
        return f"the {year // 10 * 10}s{era}"
    if precision == _CENTURY:
        century = (year - 1) // 100 + 1
        return f"the {century}th century{era}"
    if precision == _MILLENNIUM:
        return f"the {(year - 1) // 1000 + 1}th millennium{era}"
    return f"about {year}{era}"


class CatalogueFetcher:
    """Dispatches each source specification to the client for its kind (production ``DocumentFetcher``)."""

    def __init__(self, user_agent: str, delay_seconds: float = 0.6) -> None:
        self._clients: dict[SourceKind, MediaWikiTextClient | WikidataClient] = {
            SourceKind.WIKIPEDIA: MediaWikiTextClient(SourceKind.WIKIPEDIA, user_agent, delay_seconds),
            SourceKind.WIKIVOYAGE: MediaWikiTextClient(SourceKind.WIKIVOYAGE, user_agent, delay_seconds),
            SourceKind.WIKIDATA: WikidataClient(user_agent, delay_seconds),
        }

    def fetch(self, source: SourceSpec) -> SourceDocument:
        return self._clients[source.kind].fetch(source)

    def current_revision(self, source: SourceSpec) -> int | None:
        client = self._clients[source.kind]
        if isinstance(client, MediaWikiTextClient):
            return client.current_revision(source.locator)
        return None


def load_source_catalogue(path: Path) -> dict[str, list[SourceSpec]]:
    """``data/corpus/sources.json``: per landmark, the ordered list of source specifications."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusError(f"cannot read source catalogue {path}: {exc}") from exc
    landmarks = data.get("landmarks") if isinstance(data, dict) else None
    if not isinstance(landmarks, dict):
        raise CorpusError(f"source catalogue {path} needs a 'landmarks' object")
    catalogue: dict[str, list[SourceSpec]] = {}
    for landmark_id, entries in landmarks.items():
        if not isinstance(entries, list):
            raise CorpusError(f"source catalogue {path}: {landmark_id} must list sources")
        specs: list[SourceSpec] = []
        for entry in entries:
            try:
                specs.append(
                    SourceSpec(
                        kind=SourceKind(str(entry["kind"])),
                        locator=str(entry["locator"]),
                        landmark_id=str(landmark_id),
                        scope=SourceScope(str(entry.get("scope", "landmark"))),
                        note=str(entry.get("note", "")),
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise CorpusError(f"source catalogue {path}: invalid entry for {landmark_id}: {exc}") from exc
        catalogue[str(landmark_id)] = specs
    return catalogue


def write_corpus(
    directory: Path, chunks: Sequence[CorpusChunk], meta: Mapping[str, Any], aliases: AliasTable
) -> None:
    """Write ``chunks.jsonl`` (one chunk per line), ``corpus.json`` (documents, sources, duplicates,
    conflicts, license summary) and ``aliases.json`` with LF line endings."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / CHUNKS_FILE).open("w", encoding="utf-8", newline="\n") as handle:
        for chunk in chunks:
            handle.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")
    with (directory / META_FILE).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
    with (directory / ALIASES_FILE).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(aliases.to_records(), indent=1, ensure_ascii=False) + "\n")


def read_corpus(directory: Path, license_table: LicenseTable | None = None) -> list[CorpusChunk]:
    """Load and validate every chunk; any missing file, malformed line, unknown key, control character,
    invalid URL or inadmissible license raises ``CorpusError`` (fail closed)."""
    table = license_table or LicenseTable()
    path = directory / CHUNKS_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise CorpusError(f"corpus chunks missing or unreadable: {path}: {exc}") from exc
    chunks: list[CorpusChunk] = []
    seen: set[str] = set()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise CorpusError(f"{path}:{number}: malformed JSON: {exc}") from exc
        chunk = _chunk_from_record(record, f"{path}:{number}", table)
        if chunk.chunk_id in seen:
            raise CorpusError(f"{path}:{number}: duplicate chunk id {chunk.chunk_id}")
        seen.add(chunk.chunk_id)
        chunks.append(chunk)
    return chunks


def _chunk_from_record(record: Any, where: str, table: LicenseTable) -> CorpusChunk:
    if not isinstance(record, dict):
        raise CorpusError(f"{where}: chunk record must be an object")
    keys = set(record)
    missing = _REQUIRED_CHUNK_KEYS - keys
    unknown = keys - _REQUIRED_CHUNK_KEYS - _OPTIONAL_CHUNK_KEYS
    if missing or unknown:
        raise CorpusError(f"{where}: missing keys {sorted(missing)}, unknown keys {sorted(unknown)}")
    text = record["text"]
    if not isinstance(text, str) or not text.strip() or len(text) > _MAX_TEXT_CHARS:
        raise CorpusError(
            f"{where}: chunk text must be a non-empty string of at most {_MAX_TEXT_CHARS} chars"
        )
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):  # noqa: PLR2004 - ASCII control range
        raise CorpusError(f"{where}: chunk text contains control characters")
    for key in ("chunk_id", "doc_id", "landmark_id", "source_url", "license", "attribution_text"):
        if not isinstance(record[key], str) or not record[key].strip():
            raise CorpusError(f"{where}: {key} must be a non-empty string")
    if not isinstance(record["position"], int) or record["position"] < 0:
        raise CorpusError(f"{where}: position must be a non-negative integer")
    try:
        url = normalize_url(record["source_url"])
    except ValueError as exc:
        raise CorpusError(f"{where}: invalid source_url: {exc}") from exc
    if not url.startswith(("https://", "http://")):
        raise CorpusError(f"{where}: source_url must be http(s)")
    decision = table.classify(record["license"])
    if not decision.admissible:
        raise CorpusError(f"{where}: license {record['license']!r} is not admissible")
    try:
        return CorpusChunk(**{key: record[key] for key in keys})
    except TypeError as exc:
        raise CorpusError(f"{where}: {exc}") from exc


def read_corpus_metadata(directory: Path) -> dict[str, Any]:
    path = directory / META_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusError(f"corpus metadata missing or malformed: {path}: {exc}") from exc
    if not isinstance(data, dict) or "documents" not in data:
        raise CorpusError(f"corpus metadata {path} needs a 'documents' list")
    return data


def read_aliases(directory: Path) -> AliasTable | None:
    """The build's alias table, or ``None`` for a corpus written before Milestone 6."""
    path = directory / ALIASES_FILE
    if not path.exists():
        return None
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusError(f"alias table malformed: {path}: {exc}") from exc
    if not isinstance(records, list):
        raise CorpusError(f"alias table {path} must be a list")
    return AliasTable.from_records(records)


def read_conflicts(meta: Mapping[str, Any]) -> list[Conflict]:
    """Conflicts recorded by the build (format version 2); an older corpus has none."""
    conflicts: list[Conflict] = []
    for entry in meta.get("conflicts", []):
        if not isinstance(entry, dict):
            raise CorpusError("corpus.json: conflicts must be objects")
        try:
            claims = tuple(
                Claim(
                    str(c["chunk_id"]),
                    str(entry["landmark_id"]),
                    str(entry["attribute"]),
                    float(c["value"]),
                    str(c["unit"]),
                    str(c.get("snippet", "")),
                )
                for c in entry["claims"]
            )
            conflicts.append(Conflict(str(entry["landmark_id"]), str(entry["attribute"]), claims))
        except (KeyError, TypeError, ValueError) as exc:
            raise CorpusError(f"corpus.json: malformed conflict entry: {exc}") from exc
    return conflicts


def documents_by_id(meta: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(doc["doc_id"]): dict(doc) for doc in meta.get("documents", []) if isinstance(doc, dict)}
