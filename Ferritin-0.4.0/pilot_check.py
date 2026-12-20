"""Offline audit of citation locations on the two development PDFs.

Run rules before reading any labels. Never infer clinical correctness from a
matching quote, metadata, or the number of extracted cards.
"""
import json
from collections import defaultdict

import pymupdf

from extract import norm
from logic import CORPUS, PARAMS, REFERENCES, digest, make_project, process
from models import ROOT

FILES = ("BSG_2021.pdf", "ferwon_2019.pdf")
FIELDS = ("kind", "direction", "section")


def extract_sources():
    """Run the same complete PDF pipeline as a fresh upload, without a model."""
    project = make_project()
    pages = {}
    for name in FILES:
        data = (CORPUS / name).read_bytes()
        ref = REFERENCES.get(digest(data), {})
        if ref.get("filename") != name or ref.get("role") != "development":
            raise ValueError(f"Проверьте исходный PDF и его SHA-256 в манифесте: {name}")
        process(project, data, name)
        # Read the original text layer independently of the card's quote_found.
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            for number, page in enumerate(pdf, 1):
                pages[name, number] = norm(page.get_text())
    return project, pages


def audit(project, pages, labels):
    """Count each labelled location once. Retain overlaps for human review."""
    documents = {d["id"]: d for d in project["documents"]}
    by_page = defaultdict(list)
    sources = {}
    for card in project["evidence_cards"]:
        name = documents[card["document_id"]]["filename"]
        spans = card.get("source_spans") or [card]
        sources[card["id"]] = {"filename": name, "pages": [s["page"] for s in spans]}
        for span in spans:
            by_page[name, span["page"]].append((card, norm(span["quote"]), len(spans)))

    results = []
    seen_ids, locations, candidates = set(), set(), set()
    for label in labels:
        key = (label["filename"], label["page"])
        quote = norm(label["quote"])
        if not quote or label["id"] in seen_ids or (key, quote) in locations:
            raise ValueError(f"Пустое или повторное окно: {label['id']}")
        seen_ids.add(label["id"])
        locations.add((key, quote))
        occurrences = pages.get(key, "").count(quote)
        matches, overlaps = [], []
        for card, part, count in by_page[key]:
            if not part or (part not in quote and quote not in part):
                continue
            candidates.add(card["id"])
            if count != 1 or part != quote or norm(card["quote"]) != quote:
                overlaps.append(card["id"])
                continue
            matches.append({
                "card_id": card["id"], "text": card["text"],
                "fields": {k: card[k] for k in (*FIELDS, *PARAMS)},
                "metadata_mismatches": [k for k in FIELDS if label[k] != card[k]],
                "issues": card["issues"],
            })

        unique = occurrences == 1 and len(matches) == 1
        results.append({
            "id": label["id"], "filename": key[0], "page": key[1], "quote": quote,
            "source_occurrences": occurrences, "exact_candidates": matches,
            "overlap_candidates": overlaps,
            "unique_location_match": unique,
            "metadata_match": not matches[0]["metadata_mismatches"] if unique else None,
            "expected_metadata": {k: label[k] for k in FIELDS},
            "review_checklist": label["essential"],
        })

    stats = project["processing_report"]
    return {
        "scope": "pilot_locations_only", "clinical_correctness": None,
        "engine": stats["engine"],
        "documents": [{k: d[k] for k in ("filename", "sha256", "pages", "skipped_pages")}
                      for d in documents.values()],
        "processing": {k: stats[k] for k in ("processed_pages", "total_pages", "errors",
                                              "elapsed_seconds", "requests", "input_tokens",
                                              "output_tokens", "cost_usd")},
        "cards": len(project["evidence_cards"]), "theses": len(project["recommendations"]),
        "grouped_sources": [
            {"thesis_id": r["id"], "sources": [sources[c] for c in r["evidence_ids"]]}
            for r in project["recommendations"] if len(r["evidence_ids"]) > 1
        ],
        "cards_without_window_candidate": len(project["evidence_cards"]) - len(candidates),
        "windows": len(results),
        "windows_in_source": sum(r["source_occurrences"] > 0 for r in results),
        "unique_location_matches": sum(r["unique_location_match"] for r in results),
        "metadata_matches": sum(r["metadata_match"] is True for r in results),
        "details": results,
    }


def run():
    project, pages = extract_sources()
    labels = json.loads((ROOT / "docs" / "pilot.json").read_text(encoding="utf-8"))
    return audit(project, pages, labels)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
