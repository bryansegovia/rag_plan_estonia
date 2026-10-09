"""Extract page-local blocks; never reconstruct uncertain column relationships."""

from collections import Counter
import hashlib
import re

import pdfplumber

from normalization import clean_geometric_chars, normalize_text


def image_key(image):
    # Identical image bytes AND placement; size alone can conflate different figures.
    return (hashlib.sha256(image["stream"].get_data()).hexdigest(),
            *(round(image[k], 1) for k in ("x0", "top", "x1", "bottom")))


def inside(char, bbox):
    x = (char["x0"] + char["x1"]) / 2
    y = (char["top"] + char["bottom"]) / 2
    return bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]


def table_matrix(page, table, tolerance=2):
    """Use actual cells, not extract()'s None placeholders from merged grids.

    Body rows must independently agree on every column boundary. Header cells
    may contain padding subdivisions, but no glyph may cross a body boundary.
    A single-column frame is narrative, not a table.
    """
    rows = [[c for c in row.cells if c is not None] for row in table.rows]
    if len(rows) < 2:
        return None, "insufficient_rows"
    body = rows[1:]
    signature = [(c[0], c[2]) for c in body[0]]
    if len(signature) < 2:
        return None, "single_column_or_frame"
    for row in body:
        if len(row) != len(signature):
            return None, "ambiguous_merged_cells"
        if any(abs(c[0] - s[0]) > tolerance or abs(c[2] - s[1]) > tolerance
               for c, s in zip(row, signature)):
            return None, "inconsistent_column_geometry"
        if any(abs(c[1] - row[0][1]) > tolerance or abs(c[3] - row[0][3]) > tolerance for c in row):
            return None, "ambiguous_row_geometry"
    if any(abs(signature[i][1] - signature[i+1][0]) > tolerance for i in range(len(signature)-1)):
        return None, "column_gaps_or_overlap"
    header_top = min(c[1] for c in rows[0])
    header_bottom = body[0][0][1]
    # A header spanning several body rows cannot safely be assigned.
    if any(c[3] > header_bottom + tolerance for c in rows[0]):
        return None, "ambiguous_header_span"
    header_chars = [c for c in page.chars if header_top <= (c["top"]+c["bottom"])/2 < header_bottom
                    and table.bbox[0] <= (c["x0"]+c["x1"])/2 <= table.bbox[2]]
    if any(c["x0"] < edge - 0.2 and c["x1"] > edge + 0.2
           for c in header_chars if not c["text"].isspace() for edge in [s[1] for s in signature[:-1]]):
        return None, "header_crosses_column_boundary"
    body_chars = [c for c in page.chars if inside(c, table.bbox) and c["top"] >= header_bottom]
    if any(c["x0"] < edge - .2 and c["x1"] > edge + .2
           for c in body_chars if not c["text"].isspace() for edge in [s[1] for s in signature[:-1]]):
        return None, "body_text_crosses_column_boundary"

    def cell_text(bbox):
        return normalize_text(page.crop(bbox).extract_text() or "")

    header = [cell_text((x0, header_top, x1, header_bottom)) for x0, x1 in signature]
    if any(not value for value in header):
        return None, "missing_header_cells"
    matrix = [header] + [[cell_text(c) for c in row] for row in body]
    return {"header": header, "rows": matrix[1:],
            "row_bboxes": [[round(v, 3) for v in (row[0][0], row[0][1], row[-1][2], row[0][3])] for row in body],
            "column_bounds": [[round(v, 3) for v in s] for s in signature]}, None


def table_text(header, rows):
    def line(values):
        return "| " + " | ".join(v.replace("|", "\\|") for v in values) + " |"
    return "\n".join([line(header), line(["---"] * len(header)), *(line(row) for row in rows)])


def reviewed_grid(page, grid, previous_pages, tolerance=2):
    """Read reviewed geometric cells; fail closed if characters cross a boundary.

    Coordinates are tied to the document hash in the override configuration.
    Header inheritance additionally requires a verified adjacent-page table.
    """
    xs, ys = grid["x"], grid["y"]
    if len(xs) < 3 or len(ys) < 3 or xs != sorted(set(xs)) or ys != sorted(set(ys)):
        return None, "invalid_reviewed_grid"
    bbox = [xs[0], ys[0], xs[-1], ys[-1]]
    chars = [c for c in page.chars if inside(c, bbox) and not c["text"].isspace()]
    for c in chars:
        if any(c["x0"] < x - .2 and c["x1"] > x + .2 for x in xs[1:-1]):
            return None, "reviewed_grid_crosses_glyph"
        if any(c["top"] < y - .2 and c["bottom"] > y + .2 for y in ys[1:-1]):
            return None, "reviewed_grid_crosses_text_line"
    cells = [[[xs[i], ys[j], xs[i+1], ys[j+1]] for i in range(len(xs)-1)]
             for j in range(len(ys)-1)]
    matrix = [[normalize_text(page.filter(lambda obj: obj.get("object_type") != "char" or
                                         inside(obj, cell)).crop(cell).extract_text() or "")
               for cell in row] for row in cells]
    inheritance = grid.get("header_from")
    if inheritance:
        previous = next((p for p in previous_pages if p["page"] == inheritance["page"]), None)
        candidates = [b for b in previous["blocks"] if b["content_type"] == "table" and
                      all(abs(a-bb) <= tolerance for a, bb in zip(b["bbox"], inheritance["bbox"]))] if previous else []
        if len(candidates) != 1 or previous["page"] != len(previous_pages):
            return None, "unverified_header_continuation"
        source = candidates[0]
        bounds = source["table"]["column_bounds"]
        if (source["table"]["header"] != inheritance["expected_header"] or
                len(bounds) != len(xs)-1 or any(abs(a-b) > tolerance for pair, target in
                zip(bounds, zip(xs, xs[1:])) for a, b in zip(pair, target))):
            return None, "incompatible_header_continuation"
        header, body, body_cells = source["table"]["header"], matrix, cells
        header_source = {"block_id": source["id"], "page": source["page"], "bbox": source["bbox"]}
    else:
        header, body, body_cells = matrix[0], matrix[1:], cells[1:]
        header_source = {"page": len(previous_pages)+1, "bbox": [xs[0], ys[0], xs[-1], ys[1]]}
    if any(not value for value in header):
        return None, "empty_reviewed_header"
    return {"header": header, "rows": body, "column_bounds": list(map(list, zip(xs, xs[1:]))),
            "row_bboxes": [[r[0][0], r[0][1], r[-1][2], r[0][3]] for r in body_cells],
            "cell_bboxes": body_cells, "header_source": header_source,
            "review_method": "hash_bound_visually_reviewed_grid"}, None


def line_type(line):
    text = normalize_text(line["text"])
    chars = [c for c in line["chars"] if not c["text"].isspace()]
    bold = sum("Bold" in c["fontname"] for c in chars) / max(len(chars), 1)
    size = max((c["size"] for c in chars), default=12)
    if text.startswith(("Fuente:", "Fuentes:", "Nota:")):
        return "note", None
    if re.match(r"^(?:Gráfico|Gráfica|Figura|Tabla|Cuadro)\s+\d", text):
        return "caption", None
    if re.match(r"^[IVX]+\.\s", text):
        return "heading", 1
    if re.match(r"^Programa\s+\d+\s*[·.-]", text):
        return "heading", 2
    if (bold >= .80 and len(text) < 180 and not text.startswith("¿")
            and not (len(text) > 70 and text.endswith((".", "!", "?")))):
        return "heading", 2 if size >= 13 else 3
    if re.match(r"^(?:[•●⚫▪\uf0b7-]|\d+[.)])\s", text):
        return "list", None
    return "paragraph", None


def merge_bold_lines(lines, gap):
    """A wrapped bold heading or sentence is one block, not multiple headings."""
    result = []

    def bold_size(line):
        chars = [c for c in line["chars"] if not c["text"].isspace()]
        ratio = sum("Bold" in c["fontname"] for c in chars) / max(1, len(chars))
        return ratio, max((c["size"] for c in chars), default=0)

    for line in lines:
        line = dict(line)
        ratio, size = bold_size(line)
        previous = result[-1] if result else None
        previous_ratio, previous_size = bold_size(previous) if previous else (0, 0)
        if (previous and ratio >= .8 and previous_ratio >= .8 and abs(size-previous_size) < .5
                and line["top"]-previous["bottom"] <= gap
                and not previous["text"].rstrip().endswith((":", ".", "?", "!"))
                and not re.match(r"^(?:[IVX]+\.|Programa\s+\d|[•●⚫▪])", line["text"])):
            previous["text"] += " " + line["text"]
            previous["chars"] = previous["chars"] + line["chars"]
            previous["x0"] = min(previous["x0"], line["x0"])
            previous["x1"] = max(previous["x1"], line["x1"])
            previous["bottom"] = line["bottom"]
        else:
            result.append(line)
    return result


def extract_document(path, config, overrides):
    pages = []
    with pdfplumber.open(path) as pdf:
        image_counts = Counter()
        margin_counts = Counter()
        for p in pdf.pages:
            image_counts.update(set(image_key(im) for im in p.images))
            lines = p.extract_text_lines(return_chars=False)
            margin_counts.update(set(normalize_text(l["text"]) for l in lines
                                     if l["top"] < p.height * config["margin_fraction"]
                                     or l["bottom"] > p.height * (1-config["margin_fraction"])))
            p.close()
        for number, p in enumerate(pdf.pages, 1):
            raw = p.extract_text() or ""
            _, removed = clean_geometric_chars(p.chars)
            clean = p.filter(lambda obj: obj.get("object_type") != "char" or not
                             (obj["text"].isspace() and obj["x1"]-obj["x0"] <= .01))
            warnings = []
            if not raw.strip():
                warnings.append({"code": "no_extractable_text"})
            if removed:
                warnings.append({"code": "zero_width_spaces_removed", "count": removed})
            figures = []
            for im in p.images:
                if image_counts[image_key(im)] < config["repeated_image_min_pages"]:
                    figures.append({"bbox": [round(im[k], 3) for k in ("x0", "top", "x1", "bottom")]})
            if figures:
                warnings.append({"code": "image_content_not_extracted", "regions": figures})
            tables, problems = [], []
            reviewed_regions = []
            grid_regions = []
            for grid in overrides.get("reviewed_grids", {}).get(str(number), []):
                bbox = [grid["x"][0], grid["y"][0], grid["x"][-1], grid["y"][-1]]
                grid_regions.append(bbox)
                matrix, reason = reviewed_grid(clean, grid, pages, config["table_geometry_tolerance"])
                if matrix:
                    tables.append({"content_type": "table", "text": table_text(matrix["header"], matrix["rows"]),
                                   "bbox": bbox, "table": matrix, "origin": "native"})
                    reviewed_regions.append(bbox)
                else:
                    problems.append({"candidate": "reviewed_grid", "bbox": bbox, "reason": reason,
                                     "action": "preserved_as_unstructured_text"})
            for i, table in enumerate(clean.find_tables(), 1):
                # Padding rectangles may generate nested candidates inside a reviewed grid.
                if any(region[0]-.5 <= table.bbox[0] and table.bbox[2] <= region[2]+.5 and
                       region[1]-.5 <= table.bbox[1] and table.bbox[3] <= region[3]+.5
                       for region in grid_regions):
                    continue
                # The p.142 candidate includes title bands above the actual grid.
                if any(inside({"x0": table.bbox[0], "x1": table.bbox[2],
                               "top": table.bbox[1], "bottom": table.bbox[3]}, region)
                       for region in grid_regions):
                    continue
                matrix, reason = table_matrix(clean, table, config["table_geometry_tolerance"])
                bbox = [round(v, 3) for v in table.bbox]
                if matrix:
                    tables.append({"content_type": "table", "text": table_text(matrix["header"], matrix["rows"]),
                                   "bbox": bbox, "table": matrix, "origin": "native"})
                else:
                    if any(all(abs(a-b) <= config["table_geometry_tolerance"] for a, b in zip(bbox, region))
                           for region in overrides.get("narrative_regions", {}).get(str(number), [])):
                        reason = "verified_narrative_frame"
                    problem = {"candidate": i, "bbox": bbox, "reason": reason,
                               "action": "preserved_as_unstructured_text"}
                    problems.append(problem)
            for rule in overrides.get("reviewed_cell_whitespace", []):
                if rule["page"] != number:
                    continue
                for table in tables:
                    if any(abs(a-b) > config["table_geometry_tolerance"] for a, b in zip(table["bbox"], rule["bbox"])):
                        continue
                    changes = []
                    for row_index, row in enumerate(table["table"]["rows"]):
                        for column, value in enumerate(row):
                            after = value
                            for before, replacement in rule["replacements"].items():
                                after = after.replace(before, replacement)
                            if after != value:
                                if re.sub(r"\s", "", after) != re.sub(r"\s", "", value):
                                    raise ValueError("Reviewed whitespace correction alters characters")
                                changes.append({"row": row_index, "column": column,
                                                "native_text": value, "normalized_text": after})
                                row[column] = after
                    if changes:
                        table["transformations"] = {"reviewed_whitespace_joins": changes}
                        table["text"] = table_text(table["table"]["header"], table["table"]["rows"])
                        warnings.append({"code": "reviewed_cell_whitespace_joins", "count": len(changes)})
            if reviewed_regions:
                warnings.append({"code": "reviewed_table_geometry", "regions": reviewed_regions})
            if problems:
                warnings.append({"code": "table_candidates_rejected", "candidates": problems})
            lines = clean.filter(lambda obj: obj.get("object_type") != "char" or not
                                 any(inside(obj, t["bbox"]) for t in tables)).extract_text_lines(return_chars=True)
            lines = merge_bold_lines(lines, config["paragraph_gap"])
            blocks = []
            removed_margins = []
            current = None
            last_bottom = 0
            for line in lines:
                text = normalize_text(line["text"])
                if not text:
                    continue
                margin = line["top"] < p.height*config["margin_fraction"] or line["bottom"] > p.height*(1-config["margin_fraction"])
                if margin and margin_counts[text] >= config["margin_repeat_min_pages"]:
                    removed_margins.append(text)
                    continue
                kind, level = line_type(line)
                if text in overrides.get("paragraph_emphasis", {}).get(str(number), []):
                    kind, level = "paragraph", None
                if any(rule["page"] == number and text.startswith(rule["note_prefix"])
                       for rule in overrides.get("table_notes", [])):
                    kind, level = "note", None
                # A rejected table retains line boundaries, never implied column associations.
                uncertain = next((q for q in problems if q["reason"] != "verified_narrative_frame" and
                                  q["bbox"][1] <= line["top"] < q["bbox"][3]), None)
                if uncertain:
                    kind, level = "paragraph", None
                has_table_between = current and any(last_bottom <= t["bbox"][1] < line["top"] for t in tables)
                continuation = (current and current["content_type"] == "list" and kind == "paragraph")
                continuation = continuation or (current and current["content_type"] == "note" and
                    kind == "paragraph" and any(rule["page"] == number and
                    current["text"].startswith(rule["note_prefix"]) for rule in overrides.get("table_notes", [])))
                merge = (current and not has_table_between and (kind == current["content_type"] or continuation)
                         and line["top"] - last_bottom <= config["paragraph_gap"]
                         and kind not in ("heading", "list")
                         and bool(uncertain) == current.get("uncertain_table", False))
                if merge:
                    current["text"] += ("\n" if uncertain else " ") + text
                    current["bbox"][2] = max(current["bbox"][2], round(line["x1"], 3))
                    current["bbox"][3] = round(line["bottom"], 3)
                else:
                    current = {"content_type": kind, "text": text,
                               "bbox": [round(line[k], 3) for k in ("x0", "top", "x1", "bottom")],
                               "origin": "native"}
                    if level:
                        current["heading_level"] = level
                    if uncertain:
                        current["uncertain_table"] = True
                    blocks.append(current)
                last_bottom = line["bottom"]
            blocks.extend(tables)
            if str(number) in overrides.get("headings", {}):
                blocks.append({"content_type": "heading", "heading_level": 1,
                               "text": overrides["headings"][str(number)],
                               "bbox": None, "origin": "visual_transcription"})
                warnings.append({"code": "reviewed_heading_transcription", "coverage": "main_title_only"})
            blocks.sort(key=lambda b: b["bbox"][1] if b["bbox"] else -1)
            for j, block in enumerate(blocks, 1):
                block.update(id=f"p{number:03d}-b{j:03d}", page=number)
            for rule in overrides.get("table_notes", []):
                if rule["page"] != number:
                    continue
                table_blocks = [b for b in blocks if b["content_type"] == "table" and
                                b["table"]["header"] == rule["table_header"]]
                notes = [b for b in blocks if b["text"].startswith(rule["note_prefix"])]
                if len(table_blocks) == len(notes) == 1:
                    table_blocks[0]["associated_note_ids"] = [notes[0]["id"]]
                    notes[0]["associated_table_id"] = table_blocks[0]["id"]
            for rule in overrides.get("cross_page_continuations", []):
                if rule["page"] == number and pages and blocks:
                    before, after = pages[-1]["blocks"][-1], blocks[0]
                    if (before["content_type"] == after["content_type"] == "paragraph" and
                            before["text"].endswith(rule["previous_suffix"]) and
                            after["text"].startswith(rule["prefix"])):
                        after["continues_block_id"] = before["id"]
            for rule in overrides.get("table_contexts", []):
                if rule["page"] != number:
                    continue
                targets = [b for b in blocks if b["content_type"] == "table" and
                           b["table"]["header"] == rule["table_header"]]
                contexts = [b for b in blocks if b["content_type"] == "paragraph" and
                            b["text"].startswith(rule["paragraph_prefix"])]
                if len(targets) == len(contexts) == 1:
                    targets[0]["associated_context_ids"] = [contexts[0]["id"]]
                    contexts[0]["associated_table_id"] = targets[0]["id"]
            for block in blocks:
                if block.get("uncertain_table"):
                    block["relational_eligible"] = False
                    block["coverage_status"] = "limited_unstructured_table"
            for warning in warnings:
                applied = warning["code"] in ("zero_width_spaces_removed", "reviewed_heading_transcription",
                                               "reviewed_table_geometry", "reviewed_cell_whitespace_joins")
                warning.update(severity="info" if applied or warning["code"] == "no_extractable_text" else "medium",
                               category="transformation" if applied else "coverage",
                               status="applied" if applied else "unresolved")
            pages.append({"page": number, "has_extractable_text": bool(raw.strip()),
                          "has_informative_images": number in overrides.get("informative_image_pages", []),
                          "raw_text": raw, "normalized_text": "\n\n".join(b["text"] for b in blocks),
                          "blocks": blocks, "removed_margin_text": removed_margins,
                          "transformations": {"zero_width_spaces_removed": removed,
                                              "unicode": "NFC", "spelling_correction": False},
                          "warnings": warnings})
            p.close()
    return pages
