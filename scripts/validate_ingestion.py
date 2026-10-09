"""Independently validate derived data and write current Phase 1 quality metrics."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics
import unicodedata

import pdfplumber
from chunking import Chunker, chunk_hash
from extraction import table_text

ROOT = Path(__file__).resolve().parents[1]


def main():
    def jsonl(name):
        return list(map(json.loads, (ROOT/"data"/name).read_text(encoding="utf-8").splitlines()))
    pages, chunks = jsonl("pages.jsonl"), jsonl("chunks.jsonl")
    report = json.loads((ROOT/"data/ingestion_report.json").read_text(encoding="utf-8"))
    baseline = json.loads((ROOT/"data/quality_metrics_before_corrections.json").read_text(encoding="utf-8"))
    blocks = {b["id"]: b for p in pages for b in p["blocks"]}
    config = report["config"]
    counter = Chunker(config)
    sha = hashlib.sha256((ROOT/"documents/PlanEstonia.pdf").read_bytes()).hexdigest()
    errors = defaultdict(list)
    used = defaultdict(list)
    program_state, current, markers = {}, None, []
    for b in blocks.values():
        if b.get("heading_level") == 1:
            current = None
        if re.match(r"^Programa\s+\d+\s*[·.-]", b["text"]):
            markers.append(b)
            current = b["id"]
            if b["content_type"] != "heading":
                errors["program_not_heading"].append(b["id"])
        program_state[b["id"]] = current
    for c in chunks:
        ident = c["id"]
        if c["chunk_sha256"] != chunk_hash(c) or c["document_sha256"] != sha:
            errors["hash"].append(ident)
        if not c["text"].strip() or c["token_count"] != counter.count(c["text"]):
            errors["text_or_tokens"].append(ident)
        if c["pages"] != sorted({s["page"] for s in c["source_spans"]}):
            errors["pages"].append(ident)
        if (c["page_start"], c["page_end"]) != (min(c["pages"]), max(c["pages"])):
            errors["page_range"].append(ident)
        if c["source_block_ids"] != list(dict.fromkeys(s["block_id"] for s in c["source_spans"])):
            errors["block_list"].append(ident)
        if {program_state[s["block_id"]] for s in c["source_spans"]} != {c["program_heading_id"]}:
            errors["program_boundary"].append(ident)
        if c["program"] != (blocks[c["program_heading_id"]]["text"] if c["program_heading_id"] else None):
            errors["program_context"].append(ident)
        rows, headers, atoms = [], [], []
        for s in c["source_spans"]:
            b = blocks[s["block_id"]]
            used[b["id"]].append(s)
            if b["page"] != s["page"]:
                errors["source_page"].append(ident)
            if b["content_type"] == "table":
                headers.append(b["table"]["header"])
                rows.extend(b["table"]["rows"][i] for i in s["row_indices"])
            else:
                start, end = s["char_start"], s["char_end"]
                if not 0 <= start < end <= len(b["text"]):
                    errors["offset"].append(ident)
                atoms.append((b["text"][start:end], s))
        native_text = ""
        previous = None
        for text, s in atoms:
            separator = " " if previous and s.get("continues_block_id") == previous["block_id"] else "\n\n"
            native_text += (separator if native_text else "") + text
            previous = s
        if rows:
            reconstructed = table_text(headers[0], rows)+( "\n\n"+native_text if atoms else "")
            if any(h != headers[0] for h in headers):
                errors["mixed_headers"].append(ident)
        else:
            reconstructed = native_text
        if reconstructed != c["text"]:
            errors["reconstruction"].append(ident)
        if any(blocks[s["block_id"]].get("uncertain_table") for s in c["source_spans"]) and c["relational_eligible"]:
            errors["relational_coverage"].append(ident)
    for ident, b in blocks.items():
        if b["content_type"] == "table":
            if {i for s in used[ident] for i in s["row_indices"]} != set(range(len(b["table"]["rows"]))):
                errors["row_coverage"].append(ident)
        else:
            positions = {i for s in used[ident] for i in range(s["char_start"], s["char_end"])}
            if any(i not in positions and not char.isspace() for i, char in enumerate(b["text"])):
                errors["character_coverage"].append(ident)
    def chars(text):
        return Counter(c for c in unicodedata.normalize("NFC", text) if not c.isspace() and c not in "\u00ad\u200b")
    with pdfplumber.open(ROOT/"documents/PlanEstonia.pdf") as pdf:
        if [p["page"] for p in pages] != list(range(1,len(pdf.pages)+1)):
            errors["page_sequence"].append(True)
        for record, original in zip(pages, pdf.pages):
            n = record["page"]
            if record["raw_text"] != (original.extract_text() or ""):
                errors["native_raw_text"].append(n)
            native = []
            for b in record["blocks"]:
                if b["origin"] != "native":
                    continue
                x0,y0,x1,y1 = b["bbox"]
                if not 0 <= x0 < x1 <= original.width or not 0 <= y0 < y1 <= original.height:
                    errors["bbox"].append(b["id"])
                if b["content_type"] == "table":
                    if b["table"].get("header_source", {}).get("page", n) == n:
                        native.extend(b["table"]["header"])
                    native.extend(cell for row in b["table"]["rows"] for cell in row)
                else:
                    native.append(b["text"])
            if chars(" ".join(native)) != chars(record["raw_text"]):
                errors["native_character_multiset"].append(n)
            if record["document_sha256"] != sha:
                errors["page_hash"].append(n)
            original.close()
    protected = ["CONTEXT.md", "documents/PlanEstonia.pdf"]
    for name in protected:
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != baseline["input_sha256"][name]:
            errors["protected_file_changed"].append(name)
    counts = [c["token_count"] for c in chunks]
    metrics = {
        "audit_date": "2026-10-09", "scope": "After Phase 1 corrections; no OCR candidates ingested",
        "document_sha256": sha, "baseline": "quality_metrics_before_corrections.json",
        "corpus": {"pages": len(pages), "chunks": len(chunks), "blocks": len(blocks),
                   "tables": report["tables_extracted"], "program_markers": len(markers),
                   "program_markers_not_heading": sum(b["content_type"] != "heading" for b in markers),
                   "multipage_chunks": sum(len(c["pages"]) > 1 for c in chunks),
                   "tokens": {"min": min(counts), "max": max(counts), "mean": statistics.mean(counts), "median": statistics.median(counts)},
                   "pages_without_extractable_text": report["pages_without_extractable_text"],
                   "chunks_with_limited_relational_coverage": report["chunks_with_limited_relational_coverage"],
                   "limited_relational_pages": sorted({p for c in chunks if not c["relational_eligible"] for p in c["pages"]}),
                   "informative_images_not_extracted_pages": report["informative_images_not_extracted_pages"],
                   "ocr_blocks": sum(b["origin"].startswith("ocr") for b in blocks.values())},
        "verification": {"errors_by_check": dict(errors), "all_chunks_reconstructed": not errors.get("reconstruction"),
                         "all_source_characters_and_rows_covered": not any(errors.get(k) for k in ["row_coverage", "character_coverage"]),
                         "protected_inputs_unchanged": not errors.get("protected_file_changed"),
                         "scope_note": "Native character multisets do not verify reading order, visual diacritics or raster data."},
        "findings": {"F01": "resolved", "F02": "resolved", "F03": "target_regions_resolved_other_regions_limited",
                     "F04": "resolved", "F05": "three_verified_whitespace_joins_resolved_diacritics_pending",
                     "F06": "resolved", "F07": "ocr_evaluated_no_candidates_ingested", "F08": "resolved_verified_boundary_only",
                     "F09": "resolved"},
        "ready_to_close_phase_1": False,
        "reason": "Visual-data coverage and native diacritics remain limited; unreviewed tables are explicitly ineligible for relational use.",
    }
    if report["chunks_generated"] != len(chunks) or report["pages_processed"] != len(pages):
        metrics["verification"]["errors_by_check"]["report_counts"] = [True]
    test_path = ROOT/"data/test_results.txt"
    if test_path.exists():
        test = test_path.read_text(encoding="utf-8")
        match = re.search(r"Ran (\d+) tests in ([\d.]+)s", test)
        metrics["tests"] = {"count": int(match[1]), "duration_seconds": float(match[2]),
                            "passed": test.rstrip().endswith("OK")} if match else {"passed": False}
    metrics["derived_sha256"] = {name: hashlib.sha256((ROOT/"data"/name).read_bytes()).hexdigest()
                                 for name in ["pages.jsonl", "chunks.jsonl", "ingestion_report.json", "chunks_preview.md"]}
    (ROOT/"data/quality_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=True, indent=2))
    if metrics["verification"]["errors_by_check"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
