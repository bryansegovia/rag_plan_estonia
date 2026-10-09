"""Score existing OCR candidates against the visually verified reference subset."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None:
            self.row.append(self.cell.strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def main():
    ref = json.loads((ROOT/"config/ocr_reference.json").read_text(encoding="utf-8"))
    out = ROOT/"data/ocr"
    scores = {"scope": "Verified reference subset only; exact labels are not series interpretation",
              "document_sha256": ref["document_sha256"], "graph_label_recognition": [], "labor_table": {}}
    for engine in ["tesseract", "paddle"]:
        for name in ["p007", "p009-a", "p009-b"]:
            candidate = json.loads((out/f"{name}-{engine}.json").read_text(encoding="utf-8"))
            text = "\n".join(line["text"] for line in candidate["ocr_lines"]) if engine == "paddle" else candidate["text"]
            for key in (["years", "values"] if name == "p007" else ["selected_labels"]):
                expected = ref[name][key]
                missing = [value for value in expected if not re.search(r"(?<![\d.,])"+re.escape(value)+r"(?![\d.,])", text)]
                scores["graph_label_recognition"].append({"region": name, "engine": engine, "field": key,
                    "expected": len(expected), "exact_found": len(expected)-len(missing), "missing_or_corrupted": missing})
        if engine == "paddle":
            candidate = json.loads((out/"p010-paddle.json").read_text(encoding="utf-8"))
            parser = Table()
            parser.feed(candidate["text"])
            actual = parser.rows
        else:
            candidate = json.loads((out/"p010-tesseract-cells.json").read_text(encoding="utf-8"))
            actual = [[re.sub(r"\s+", " ", cell["text"]).strip() for cell in row] for row in candidate["rows"]]
        expected = [ref["p010"]["header"]]+ref["p010"]["rows"]
        errors = []
        for r in range(1,5):
            for col in range(1,6):
                got = actual[r][col] if len(actual)>r and len(actual[r])>col else ""
                if got != expected[r][col]:
                    errors.append({"row": r, "column": col, "expected": expected[r][col], "actual": got})
        scores["labor_table"][engine] = {"method": "PP-StructureV3 HTML" if engine == "paddle" else "Tesseract on manually bounded cells",
            "numeric_cells": 20, "exact_numeric_cells": 20-len(errors), "cell_errors": errors,
            "row_labels_exact": sum(len(actual)>r and bool(actual[r]) and actual[r][0] == expected[r][0] for r in range(1,5)),
            "period_headers_exact": sum(bool(actual) and len(actual[0])>i and actual[0][i] == expected[0][i] for i in range(1,6)),
            "percent_unit_preserved": bool(actual) and bool(actual[0]) and "%" in actual[0][0]}
    scores["series_interpretation"] = "Not performed; no inferred values, confidence bands or automatic series mappings"
    scores["eligible_for_automatic_ingestion"] = False
    (out/"verified_metrics.json").write_text(json.dumps(scores, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(scores, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
