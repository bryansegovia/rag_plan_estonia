"""Regression evidence from the visual audit; no retrieval or OCR in ingestion."""
from collections import Counter
import copy
import json
from pathlib import Path
import re
import sys
import unittest

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chunking import chunk_hash
from extraction import reviewed_grid, table_matrix
from normalization import normalize_text


class CorrectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = list(map(json.loads, (ROOT/"data/pages.jsonl").read_text(encoding="utf-8").splitlines()))
        cls.chunks = list(map(json.loads, (ROOT/"data/chunks.jsonl").read_text(encoding="utf-8").splitlines()))
        cls.blocks = {b["id"]: b for p in cls.pages for b in p["blocks"]}
        cls.overrides = json.loads((ROOT/"config/pdf_overrides.json").read_text(encoding="utf-8"))
        cls.report = json.loads((ROOT/"data/ingestion_report.json").read_text(encoding="utf-8"))

    def tables(self, page):
        return [b for b in self.pages[page-1]["blocks"] if b["content_type"] == "table"]

    def test_indicator_continuation_has_twelve_body_rows(self):
        first, second = self.tables(54)[1], self.tables(55)[0]
        header = ["Indicador", "Línea base declarada", "Dirección"]
        self.assertEqual(first["table"]["header"], header)
        self.assertEqual(second["table"]["header"], header)
        self.assertEqual(len(first["table"]["rows"])+len(second["table"]["rows"]), 12)
        self.assertEqual(second["table"]["rows"][0], ["Pérdida anual de patrimonio natural", "2.694 ha/año (2013-2022)", "Baja"])
        self.assertEqual(second["table"]["header_source"]["block_id"], first["id"])
        involved = [c for c in self.chunks if second["id"] in c["source_block_ids"]]
        self.assertTrue(involved)
        self.assertTrue(all("| Indicador | Línea base declarada | Dirección |" in c["text"] for c in involved))

    def test_all_32_program_markers_are_headings_and_never_crossed(self):
        state, current = {}, None
        markers = []
        for b in self.blocks.values():
            if b.get("heading_level") == 1:
                current = None
            if re.match(r"^Programa\s+\d+\s*[·.-]", b["text"]):
                self.assertEqual(b["content_type"], "heading", b["id"])
                current = b["id"]
                markers.append(b)
            state[b["id"]] = current
        self.assertEqual(len(markers), 32)
        for c in self.chunks:
            programs = {state[s["block_id"]] for s in c["source_spans"]}
            self.assertEqual(len(programs), 1, c["id"])
            self.assertEqual(c["program_heading_id"], next(iter(programs)))
            if c["program_heading_id"]:
                self.assertEqual(c["program"], self.blocks[c["program_heading_id"]]["text"])

    def test_programs_3_and_5_context(self):
        for page, title in [(77, "Programa 3 · Quito sin perder el tiempo"),
                            (95, "Programa 5 · Quito crece sin destruirse")]:
            heading = next(b for b in self.pages[page-1]["blocks"] if b["text"].startswith(title))
            involved = [c for c in self.chunks if heading["id"] in c["source_block_ids"]]
            self.assertTrue(involved)
            self.assertTrue(all(c["program"].startswith(title) and c["subsection"].startswith(title) for c in involved))
        changed = copy.deepcopy(self.chunks[0])
        changed["program"] = "Different context"
        self.assertNotEqual(chunk_hash(changed), self.chunks[0]["chunk_sha256"])

    def test_reviewed_legal_cells_do_not_interleave(self):
        table = self.tables(131)[0]["table"]
        self.assertEqual(table["header"], ["Norma y artículo", "Qué dice", "Qué habilita en este plan"])
        self.assertEqual(len(table["rows"]), 13)
        first = table["rows"][0]
        self.assertEqual(first[0], "COOTAD, art. 87, lit. a)")
        self.assertIn("facultad normativa mediante ordenanzas", first[1])
        self.assertNotIn("Base de todas", first[1])
        self.assertEqual(first[2], "Base de todas las ordenanzas del plan")

    def test_financial_total_ranges_preserve_columns(self):
        table = self.tables(150)[0]["table"]
        self.assertEqual(len(table["rows"]), 6)
        self.assertEqual(table["rows"][-1], ["TOTAL", "992,92 – 1.208,92", "1.348,15 – 1.495,15",
                                             "2.341,07 – 2.704,07", "1,24 – 1,36", "2,24 – 2,36"])
        self.assertEqual(table["header"][-2:], ["Multiplicador de apalancamiento", "Ratio de cobertura"])

    def test_financial_table_keeps_unit_and_period_with_every_fragment(self):
        block = self.tables(150)[0]
        context = self.blocks[block["associated_context_ids"][0]]
        involved = [c for c in self.chunks if block["id"] in c["source_block_ids"]]
        self.assertTrue(involved)
        for c in involved:
            self.assertIn(context["id"], c["source_block_ids"])
            self.assertIn("Cifras en millones de dolares", c["text"])
            self.assertIn("2027-2031", c["text"])

    def test_security_and_comparison_grids(self):
        security = self.tables(32)[0]["table"]
        self.assertEqual(len(security["rows"]), 10)
        # Native layer has "Calderon"; do not invent a diacritic repair here.
        self.assertEqual(security["rows"][0], ["Calderon", "11", "165", "2.517", "+2,40%", "SI", "2 / 0"])
        self.assertEqual(security["rows"][-2][1], "8 (por diferencia)")
        budget = self.tables(142)[0]["table"]
        self.assertEqual(len(budget["rows"]), 5)
        self.assertEqual(budget["rows"][-1][1:5], ["$929,858,336", "$1,023,697,616", "$93,839,280", "10.1%"])

    def test_grid_crossing_glyph_fails_closed(self):
        class Page:
            chars = [{"text": "X", "x0": 9, "x1": 11, "top": 1, "bottom": 4}]
        grid = {"x": [0, 10, 20], "y": [0, 5, 10]}
        matrix, reason = reviewed_grid(Page(), grid, [])
        self.assertIsNone(matrix)
        self.assertEqual(reason, "reviewed_grid_crosses_glyph")

    def test_inherited_header_requires_verified_compatible_source(self):
        grid = copy.deepcopy(self.overrides["reviewed_grids"]["55"][0])
        grid["header_from"]["expected_header"] = ["Wrong", "Header", "Roles"]
        with pdfplumber.open(ROOT/"documents/PlanEstonia.pdf") as pdf:
            matrix, reason = reviewed_grid(pdf.pages[54], grid, self.pages[:54])
        self.assertIsNone(matrix)
        self.assertEqual(reason, "incompatible_header_continuation")

    def test_table_and_interpolation_note_retrieved_together(self):
        table = next(b for b in self.tables(14) if b["table"]["header"] == ["Año", "Población total DMQ"])
        note = self.blocks[table["associated_note_ids"][0]]
        self.assertEqual(note["content_type"], "note")
        self.assertTrue(note["text"].endswith("datos oficiales."))
        self.assertEqual(note["associated_table_id"], table["id"])
        involved = [c for c in self.chunks if table["id"] in c["source_block_ids"]]
        self.assertTrue(involved)
        self.assertTrue(all(note["id"] in c["source_block_ids"] and note["text"] in c["text"] for c in involved))

    def test_inline_emphasis_remains_in_same_paragraph(self):
        blocks = [b for b in self.pages[2]["blocks"] if "lo que podemos llegar a ser." in b["text"]]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["content_type"], "paragraph")
        self.assertIn("recordar quiénes somos y lo que podemos llegar a ser.", blocks[0]["text"])
        self.assertTrue(any("recordar quiénes somos y lo que podemos llegar a ser." in c["text"] for c in self.chunks))

    def test_verified_page_continuation_has_single_space_and_two_sources(self):
        involved = [c for c in self.chunks if "del Cuerpo de Agentes con el COESCOP" in c["text"]]
        self.assertTrue(involved)
        self.assertTrue(any({49,50}.issubset(c["pages"]) for c in involved))
        self.assertTrue(any(s.get("continues_block_id") for c in involved for s in c["source_spans"]))

    def test_only_verified_cell_whitespace_changed(self):
        b = self.tables(50)[0]
        changes = b["transformations"]["reviewed_whitespace_joins"]
        self.assertEqual(len(changes), 3)
        self.assertIn("Monopolio natural", b["text"])
        self.assertNotIn("cuy a", b["text"])
        self.assertNotIn("q ue", b["text"])
        for change in changes:
            self.assertEqual(re.sub(r"\s", "", change["native_text"]), re.sub(r"\s", "", change["normalized_text"]))

    def test_unreviewed_table_and_informative_image_limitations_explicit(self):
        limited = [c for c in self.chunks if "unstructured_table_region" in c["warnings"]]
        self.assertTrue(limited)
        self.assertTrue(all(c["relational_eligible"] is False for c in limited))
        for n in [7,9,10]:
            involved = [c for c in self.chunks if n in c["pages"]]
            self.assertTrue(all(any(l["page"] == n for l in c["coverage_limitations"]) for c in involved))
            self.assertTrue(all("informative_image_content_not_extracted" in c["warnings"] for c in involved))
        self.assertTrue(all(b["origin"] != "ocr_candidate" for b in self.blocks.values()))

    def test_diagnostic_status_and_severity(self):
        for p in self.pages:
            for w in p["warnings"]:
                self.assertIn(w["status"], {"applied", "unresolved"})
                self.assertIn(w["severity"], {"info", "medium"})
                if w["code"] == "zero_width_spaces_removed":
                    self.assertEqual((w["status"], w["severity"]), ("applied", "info"))
        self.assertTrue(self.report["diagnostics_by_status"]["applied"])
        self.assertTrue(self.report["diagnostics_by_status"]["unresolved"])

    def test_previously_accepted_native_tables_preserved(self):
        # Reextract baseline tables with the original conservative method.
        with pdfplumber.open(ROOT/"documents/PlanEstonia.pdf") as pdf:
            for n in [11,12,13,14,44,47,48,50,52,54,56,142]:
                p = pdf.pages[n-1]
                clean = p.filter(lambda obj: obj.get("object_type") != "char" or not
                                 (obj["text"].isspace() and obj["x1"]-obj["x0"] <= .01))
                for candidate in clean.find_tables():
                    old, _ = table_matrix(clean, candidate)
                    if old is None:
                        continue
                    new = next(b["table"] for b in self.tables(n) if
                               all(abs(a-bb) < 2 for a, bb in zip(b["bbox"], candidate.bbox)))
                    if n == 50:
                        for row in old["rows"]:
                            for i, value in enumerate(row):
                                for before, after in self.overrides["reviewed_cell_whitespace"][0]["replacements"].items():
                                    value = value.replace(before, after)
                                row[i] = value
                    self.assertEqual(new["rows"], old["rows"], (n, old["header"]))

    def test_normalization_keeps_native_digits_on_every_page(self):
        for p in self.pages:
            text = []
            for b in p["blocks"]:
                if b["origin"] != "native":
                    continue
                if b["content_type"] == "table":
                    # Inherited headers are context from the preceding page, not native characters here.
                    if b["table"].get("header_source", {}).get("page", p["page"]) == p["page"]:
                        text.extend(b["table"]["header"])
                    text.extend(cell for row in b["table"]["rows"] for cell in row)
                else:
                    text.append(b["text"])
            self.assertEqual(Counter(re.findall(r"\d", p["raw_text"])), Counter(re.findall(r"\d", " ".join(text))), p["page"])


if __name__ == "__main__":
    unittest.main()
