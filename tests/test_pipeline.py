"""Fase 1 acceptance checks; no retrieval or question-answer evaluation."""

import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from chunking import Chunker, canonical_hash, chunk_hash
from extraction import line_type, merge_bold_lines, table_matrix
from ingest import run
from normalization import clean_geometric_chars, normalize_text, sentence_parts

CONFIG = json.loads((ROOT / "config/ingestion.json").read_text(encoding="utf-8"))


def block(identifier, page, text, kind="paragraph", **extra):
    return {"id": identifier, "page": page, "text": text, "content_type": kind, **extra}


class StructuralTests(unittest.TestCase):
    def setUp(self):
        self.chunker = Chunker(CONFIG)

    def test_normalization_preserves_values_and_accents(self):
        self.assertEqual(normalize_text("  Quito\u00a0\n USD 1.041.860.027,62; 15,5%; km²; visio n"),
                         "Quito USD 1.041.860.027,62; 15,5%; km²; visio n")
        self.assertEqual(normalize_text("Misio\u0301n"), "Misión")

    def test_only_zero_advance_spaces_removed(self):
        chars = [{"text": " ", "x0": 1, "x1": 1}, {"text": " ", "x0": 1, "x1": 3},
                 {"text": "í", "x0": 2, "x1": 2}]
        kept, count = clean_geometric_chars(chars)
        self.assertEqual(count, 1)
        self.assertEqual(kept, chars[1:])

    def test_decimal_not_split_as_sentence(self):
        self.assertEqual(sentence_parts("Monto 1.041.860.027,62 USD. Otra frase."),
                         ["Monto 1.041.860.027,62 USD.", "Otra frase."])

    def test_small_sections_never_combined(self):
        blocks = [block("h1", 1, "Primera", "heading", heading_level=1),
                  block("p1", 1, "Contenido breve."),
                  block("h2", 1, "Segunda", "heading", heading_level=1),
                  block("p2", 1, "Otro contenido.")]
        chunks = self.chunker.build([{"blocks": blocks}], "test.pdf", "abc")
        self.assertEqual(len(chunks), 2)
        self.assertNotIn("Otro contenido", chunks[0]["text"])
        self.assertEqual(chunks[1]["overlap_tokens"], 0)

    def test_long_block_split_covers_every_word(self):
        text = " ".join(f"palabra{i}" for i in range(1000))
        pieces = self.chunker.split_block(block("p", 2, text), 100)
        self.assertEqual(" ".join(p["text"] for p in pieces), text)
        self.assertTrue(all(self.chunker.count(p["text"]) <= 100 for p in pieces))
        for p in pieces:
            self.assertEqual(text[p["source"]["char_start"]:p["source"]["char_end"]], p["text"])

    def test_overlap_preserves_page_and_offsets(self):
        cfg = dict(CONFIG, target_tokens=80, max_tokens=100, overlap_tokens=20)
        chunker = Chunker(cfg)
        text = "La ciudad requiere recursos para sostener los servicios municipales. " * 18
        chunks = chunker.build([{"blocks": [block("p1", 1, text)]},
                                {"blocks": [block("p2", 2, "Continuación del mismo tema.")]}], "t.pdf", "abc")
        self.assertTrue(any(c["overlap_tokens"] > 0 for c in chunks))
        self.assertTrue(all(c["token_count"] <= 100 for c in chunks))
        sources = {"p1": text, "p2": "Continuación del mismo tema."}
        for c in chunks:
            self.assertEqual(c["pages"], sorted({s["page"] for s in c["source_spans"]}))
            for s in c["source_spans"]:
                self.assertTrue(sources[s["block_id"]][s["char_start"]:s["char_end"]].strip())

    def test_chunk_hash_content_and_provenance_sensitive(self):
        chunk = self.chunker.build([{"blocks": [block("p", 1, "Texto.")]}], "t.pdf", "abc")[0]
        changed = copy.deepcopy(chunk)
        changed["source_spans"][0]["page"] = 2
        self.assertNotEqual(chunk_hash(chunk), chunk_hash(changed))
        changed = dict(chunk, text="Otro texto.")
        self.assertNotEqual(chunk_hash(chunk), chunk_hash(changed))
        self.assertEqual(canonical_hash({"a": 1, "b": 2}), canonical_hash({"b": 2, "a": 1}))

    def test_ambiguous_geometry_rejected_before_cell_assignment(self):
        table = SimpleNamespace(rows=[SimpleNamespace(cells=[(0, 0, 50, 10), (50, 0, 100, 10)]),
                                      SimpleNamespace(cells=[(0, 10, 50, 20), (50, 10, 100, 20)]),
                                      SimpleNamespace(cells=[(0, 20, 100, 30), None])])
        matrix, reason = table_matrix(None, table)
        self.assertIsNone(matrix)
        self.assertEqual(reason, "ambiguous_merged_cells")

    def test_wrapped_bold_sentence_not_fragmented_into_headings(self):
        first = "Menos espacio residual para las personas. Más ciudad para caminar, pedalear y"
        lines = []
        for i, text in enumerate((first, "vivir.")):
            lines.append({"text": text, "x0": 85, "x1": 550, "top": 100+i*15,
                          "bottom": 112+i*15,
                          "chars": [{"text": c, "size": 12, "fontname": "Cambria-Bold"} for c in text]})
        merged = merge_bold_lines(lines, 5)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["text"], first+" vivir.")
        self.assertEqual(line_type(merged[0])[0], "paragraph")

    def test_override_cannot_apply_to_changed_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.pdf"
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                run(path, Path(directory)/"out", CONFIG, {"document": "test.pdf", "document_sha256": "wrong"})


class FullDocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = [json.loads(line) for line in (ROOT/"data/pages.jsonl").read_text(encoding="utf-8").splitlines()]
        cls.chunks = [json.loads(line) for line in (ROOT/"data/chunks.jsonl").read_text(encoding="utf-8").splitlines()]
        cls.report = json.loads((ROOT/"data/ingestion_report.json").read_text(encoding="utf-8"))
        cls.blocks = {b["id"]: b for p in cls.pages for b in p["blocks"]}

    def test_all_pages_including_empty_native_pages(self):
        self.assertEqual([p["page"] for p in self.pages], list(range(1, 160)))
        empty = [p["page"] for p in self.pages if not p["raw_text"].strip()]
        self.assertEqual(empty, [1, 6, 36, 39, 58, 130, 140, 151])
        self.assertEqual(empty, self.report["pages_without_extractable_text"])
        for n in empty:
            self.assertFalse(self.pages[n-1]["has_extractable_text"])
            self.assertTrue(self.pages[n-1]["normalized_text"])
            self.assertIn("no_extractable_text", [w["code"] for w in self.pages[n-1]["warnings"]])

    def test_raw_and_normalized_text_are_separate(self):
        page = self.pages[4]
        self.assertIn("visio n", page["raw_text"])
        self.assertIn("vision", page["normalized_text"])
        self.assertNotEqual(page["raw_text"], page["normalized_text"])

    def test_valid_chunk_provenance_and_token_count(self):
        count = Chunker(CONFIG).count
        for c in self.chunks:
            self.assertTrue(c["text"].strip())
            self.assertEqual(c["token_count"], count(c["text"]))
            self.assertEqual(c["pages"], sorted({s["page"] for s in c["source_spans"]}))
            self.assertEqual((c["page_start"], c["page_end"]), (min(c["pages"]), max(c["pages"])))
            for source in c["source_spans"]:
                b = self.blocks[source["block_id"]]
                self.assertEqual(source["page"], b["page"])
                if "char_start" in source:
                    self.assertIn(b["text"][source["char_start"]:source["char_end"]], c["text"])

    def test_document_and_chunk_sha256(self):
        sha = hashlib.sha256((ROOT/"documents/PlanEstonia.pdf").read_bytes()).hexdigest()
        self.assertEqual(sha, self.report["document_sha256"])
        for c in self.chunks:
            self.assertEqual(c["document_sha256"], sha)
            self.assertEqual(c["chunk_sha256"], chunk_hash(c))

    def test_all_blocks_represented_without_dropped_rows_or_words(self):
        for identifier, b in self.blocks.items():
            sources = [s for c in self.chunks for s in c["source_spans"] if s["block_id"] == identifier]
            self.assertTrue(sources, identifier)
            if b["content_type"] == "table":
                self.assertEqual({i for s in sources for i in s["row_indices"]}, set(range(len(b["table"]["rows"]))))
            else:
                covered = set(i for s in sources for i in range(s["char_start"], s["char_end"]))
                self.assertTrue(all(i in covered or char.isspace() for i, char in enumerate(b["text"])), identifier)

    def test_table_values_and_frame_treatment(self):
        page11 = self.pages[10]
        tables = [b for b in page11["blocks"] if b["content_type"] == "table"]
        self.assertEqual(tables[0]["table"]["header"], ["Ámbito", "Población 2022", "% del DMQ"])
        self.assertIn("2.679.722", tables[0]["text"])
        category_tables = [b for b in self.pages[49]["blocks"] if b["content_type"] == "table"]
        self.assertEqual(category_tables[0]["table"]["header"], ["Categoría", "Criterio", "Régimen aplicable"])
        self.assertEqual(len(category_tables[0]["table"]["rows"]), 3)
        self.assertTrue(category_tables[0]["table"]["rows"][0][0].startswith("A. Monopolio"))
        self.assertTrue(any(b["content_type"] != "table" and "regulador económico" in b["text"] for b in self.pages[49]["blocks"]))

    def test_known_phrases_and_small_chunks(self):
        self.assertTrue(any("1.041.860.027,62" in c["text"] and 15 in c["pages"] for c in self.chunks))
        self.assertTrue(any("Acera Primero" in c["text"] and 80 in c["pages"] for c in self.chunks))
        self.assertTrue(any(200 <= c["token_count"] <= 300 for c in self.chunks))
        self.assertTrue(any(len(c["pages"]) > 1 for c in self.chunks))

    def test_content_types_and_warning_report(self):
        allowed = {"heading", "paragraph", "list", "table", "caption", "note"}
        self.assertTrue(all(b["content_type"] in allowed for b in self.blocks.values()))
        self.assertEqual(self.report["pages_with_warnings"], [p["page"] for p in self.pages if p["warnings"]])

    def test_ambiguous_table_region_remains_explicitly_unstructured(self):
        # p.131 now has a visually reviewed grid. Unreviewed p.132 stays conservative.
        page = self.pages[131]
        uncertain = [b for b in page["blocks"] if b.get("uncertain_table")]
        self.assertTrue(uncertain)
        self.assertTrue(all(b["content_type"] != "table" and "table" not in b for b in uncertain))
        self.assertTrue(any("COOTAD" in b["text"] for b in uncertain))
        ids = {b["id"] for b in uncertain}
        involved = [c for c in self.chunks if ids.intersection(c["source_block_ids"])]
        self.assertTrue(involved)
        self.assertTrue(all("unstructured_table_region" in c["warnings"] for c in involved))

    def test_full_pipeline_is_byte_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, str(ROOT/"scripts/ingest.py"), str(ROOT/"documents/PlanEstonia.pdf"),
                            "--output-dir", directory], check=True, capture_output=True)
            for name in ("pages.jsonl", "chunks.jsonl", "chunks_preview.md", "ingestion_report.json"):
                self.assertEqual((ROOT/"data"/name).read_bytes(), (Path(directory)/name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
