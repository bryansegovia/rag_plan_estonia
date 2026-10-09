"""Local-only CLI. Run from the repository root; no secrets or API services."""

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import statistics

from chunking import Chunker, canonical_hash
from extraction import extract_document

ROOT = Path(__file__).resolve().parents[1]


def write_jsonl(path, values):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for value in values:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")


def run(pdf, output, config, overrides):
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if overrides.get("document") != pdf.name:
        raise ValueError("Overrides belong to a different document")
    if overrides.get("document_sha256") and overrides["document_sha256"] != sha:
        raise ValueError("PDF SHA-256 differs from visually reviewed overrides")
    if not 0 <= config["overlap_tokens"] < config["target_tokens"] <= config["max_tokens"]:
        raise ValueError("Require 0 <= overlap < target <= maximum")
    pages = extract_document(pdf, config, overrides)
    for page in pages:
        page.update(document=pdf.name, document_sha256=sha)
    chunks = Chunker(config).build(pages, pdf.name, sha)
    if not chunks or any(not c["text"].strip() or not c["pages"] for c in chunks):
        raise ValueError("Empty output or chunk without content/provenance")
    counts = [c["token_count"] for c in chunks]
    report = {
        "document": pdf.name, "document_sha256": sha,
        "config": config, "config_sha256": canonical_hash(config),
        "overrides_sha256": canonical_hash(overrides),
        "chunk_hash_schema": "v2: document_sha256,text,section,subsection,program,program_heading_id,source_spans",
        "versions": {name: version(name) for name in ("pdfplumber", "pdfminer.six", "tiktoken")},
        "pages_processed": len(pages),
        "pages_without_extractable_text": [p["page"] for p in pages if not p["has_extractable_text"]],
        "pages_with_warnings": [p["page"] for p in pages if p["warnings"]],
        "page_warnings": [{"page": p["page"], "warnings": p["warnings"]} for p in pages if p["warnings"]],
        "diagnostics_by_status": {status: [{"page": p["page"], **w} for p in pages for w in p["warnings"]
                                           if w["status"] == status] for status in ("applied", "unresolved")},
        "chunks_with_limited_relational_coverage": [c["id"] for c in chunks if not c["relational_eligible"]],
        "informative_images_not_extracted_pages": [p["page"] for p in pages if p["has_informative_images"]],
        "tables_extracted": sum(b["content_type"] == "table" for p in pages for b in p["blocks"]),
        "table_problems": [{"page": p["page"], **q} for p in pages for w in p["warnings"]
                           if w["code"] == "table_candidates_rejected" for q in w["candidates"]],
        "block_types": dict(Counter(b["content_type"] for p in pages for b in p["blocks"])),
        "chunks_generated": len(chunks),
        "tokens": {"min": min(counts), "max": max(counts), "mean": statistics.mean(counts),
                   "median": statistics.median(counts)},
        "chunks_without_page_metadata": sum(not c["pages"] for c in chunks),
        "empty_chunks": sum(not c["text"].strip() for c in chunks),
        "chunks_above_max_tokens": [c["id"] for c in chunks if c["token_count"] > config["max_tokens"]],
        "coverage": "native_text_and_confident_tables_plus_reviewed_main_titles; images_not_interpreted"
    }
    output.mkdir(parents=True, exist_ok=True)
    write_jsonl(output / "pages.jsonl", pages)
    write_jsonl(output / "chunks.jsonl", chunks)
    (output / "ingestion_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    preview = ["# Chunks del PDF", "", "Contenido extraído; no constituye validación factual del documento."]
    for c in chunks:
        preview.extend(["", f"## {c['id']} | páginas {c['pages']} | {c['token_count']} tokens",
                        f"Sección: {c['section']} / {c['subsection']}", "", c["text"]])
    (output / "chunks_preview.md").write_text("\n".join(preview)+"\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--config", type=Path, default=ROOT / "config/ingestion.json")
    parser.add_argument("--overrides", type=Path, default=ROOT / "config/pdf_overrides.json")
    parser.add_argument("--target-tokens", type=int)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--overlap-tokens", type=int)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    for key in ("target_tokens", "max_tokens", "overlap_tokens"):
        value = getattr(args, key)
        if value is not None:
            config[key] = value
    # Scale the soft ceiling when experimenting with larger targets.
    if args.target_tokens and args.max_tokens is None:
        config["max_tokens"] = round(config["target_tokens"] * 1.3)
    report = run(args.pdf, args.output_dir, config, json.loads(args.overrides.read_text(encoding="utf-8")))
    print(json.dumps({k: report[k] for k in ("pages_processed", "chunks_generated", "tokens",
                                           "pages_without_extractable_text", "chunks_without_page_metadata")}, indent=2))


if __name__ == "__main__":
    main()
