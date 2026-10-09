"""Deterministic structural chunking, without model calls or embeddings."""

import hashlib
import json
import re

import tiktoken

from extraction import table_text
from normalization import sentence_parts


def canonical_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def chunk_hash(chunk):
    return canonical_hash({k: chunk[k] for k in ("document_sha256", "text", "section", "subsection",
                                                "program", "program_heading_id", "source_spans")})


class Chunker:
    def __init__(self, config):
        self.config = config
        self.encoding = tiktoken.get_encoding(config["encoding"])

    def count(self, text):
        return len(self.encoding.encode(text, disallowed_special=()))

    def split_block(self, block, budget):
        """Retain exact offsets in the normalized source block when splitting."""
        text = block["text"]
        pieces = []
        cursor = 0
        for sentence in sentence_parts(text):
            start = text.find(sentence, cursor)
            cursor = start + len(sentence)
            if self.count(sentence) <= budget:
                pieces.append((sentence, start, cursor))
                continue
            # Last resort: full words, never arbitrary token/byte decoding.
            words = list(re.finditer(r"\S+", sentence))
            begin = 0
            for i in range(1, len(words)+1):
                candidate = sentence[words[begin].start():words[i-1].end()]
                if self.count(candidate) > budget and i-1 > begin:
                    end = words[i-2].end()
                    pieces.append((sentence[words[begin].start():end], start+words[begin].start(), start+end))
                    begin = i-1
            if words:
                pieces.append((sentence[words[begin].start():words[-1].end()], start+words[begin].start(), start+words[-1].end()))
        return [{"text": part, "content_type": block["content_type"],
                 "source": {"block_id": block["id"], "page": block["page"],
                            "char_start": start, "char_end": end}}
                for part, start, end in pieces if part.strip()]

    def overlap(self, atoms):
        goal = self.config["overlap_tokens"]
        if not goal:
            return []
        suffix = []
        for atom in reversed(atoms):
            # Tables and headings never become narrative overlap.
            if atom["content_type"] in ("heading", "table"):
                break
            candidate = [atom] + suffix
            if self.count("\n\n".join(a["text"] for a in candidate)) > goal:
                break
            suffix = candidate
        return suffix

    def build(self, pages, document, sha):
        chunks = []
        blocks_by_id = {b["id"]: b for p in pages for b in p["blocks"]}
        section = None
        subsection = None
        program = None
        program_heading_id = None
        group = []
        target = self.config["target_tokens"]
        maximum = self.config["max_tokens"]

        def render(atoms):
            text = ""
            previous = None
            for atom in atoms:
                continues = (previous and atom["source"].get("continues_block_id") ==
                             previous["source"]["block_id"])
                text += (" " if continues else "\n\n") if text else ""
                text += atom["text"]
                previous = atom
            return text

        def emit(atoms, context, overlap_count=0, text=None):
            if not atoms:
                return
            text = text if text is not None else render(atoms)
            sources = [a["source"] for a in atoms]
            numbers = sorted({s["page"] for s in sources})
            count = self.count(text)
            chunk = {"id": f"chunk-{len(chunks)+1:06d}", "document": document,
                     "document_sha256": sha, "page_start": numbers[0], "page_end": numbers[-1],
                     "pages": numbers, "section": context[0], "subsection": context[1],
                     "program": context[2], "program_heading_id": context[3],
                     "chunk_index": len(chunks)+1, "text": text, "token_count": count,
                     "content_types": sorted({a["content_type"] for a in atoms}),
                     "source_block_ids": list(dict.fromkeys(s["block_id"] for s in sources)),
                     "source_spans": sources, "overlap_tokens": overlap_count,
                     "warnings": ["indivisible_unit_exceeds_max_tokens"] if count > maximum else []}
            if any(blocks_by_id[s["block_id"]].get("uncertain_table") for s in sources):
                chunk["warnings"].append("unstructured_table_region")
            chunk["relational_eligible"] = "unstructured_table_region" not in chunk["warnings"]
            chunk["coverage_limitations"] = [
                {"page": p["page"], "code": w["code"], "regions": w.get("regions", [])}
                for p in pages if p.get("page") in numbers for w in p.get("warnings", [])
                if w["code"] == "image_content_not_extracted" and
                p.get("has_informative_images", False)]
            if chunk["coverage_limitations"]:
                chunk["warnings"].append("informative_image_content_not_extracted")
            chunk["chunk_sha256"] = chunk_hash(chunk)
            chunks.append(chunk)

        def flush():
            if not group:
                return
            context = (section, subsection, program, program_heading_id)
            buffer = []
            inherited = 0

            def flush_buffer():
                nonlocal buffer, inherited
                emit(buffer, context, inherited)
                buffer, inherited = [], 0

            index = 0
            while index < len(group):
                block = group[index]
                if block["content_type"] == "table":
                    flush_buffer()
                    header = block["table"]["header"]
                    geometry = block["table"]["column_bounds"]
                    table_atoms = []
                    notes = []
                    # Only adjacent tables with identical headers AND column geometry.
                    while index < len(group) and group[index]["content_type"] == "table":
                        b = group[index]
                        bounds = b["table"]["column_bounds"]
                        same_geometry = len(bounds) == len(geometry) and all(
                            abs(x-y) <= self.config["table_geometry_tolerance"]
                            for left, right in zip(bounds, geometry) for x, y in zip(left, right))
                        if b["table"]["header"] != header or not same_geometry:
                            break
                        for row_index, row in enumerate(b["table"]["rows"]):
                            table_atoms.append({"text": "", "row": row, "content_type": "table",
                                                "source": {"block_id": b["id"], "page": b["page"],
                                                           "row_indices": [row_index], "header_repeated": True}})
                        for note_id in b.get("associated_note_ids", []) + b.get("associated_context_ids", []):
                            note = blocks_by_id[note_id]
                            notes.append({"text": note["text"], "content_type": note["content_type"],
                                          "source": {"block_id": note_id, "page": note["page"],
                                                     "char_start": 0, "char_end": len(note["text"]),
                                                     "associated_table_id": b["id"]}})
                        index += 1
                    def render_table(part):
                        return table_text(header, [a["row"] for a in part]) + ("\n\n" + render(notes) if notes else "")
                    part = []
                    for atom in table_atoms:
                        candidate = part + [atom]
                        rendered = render_table(candidate)
                        if part and self.count(rendered) > target:
                            emit(part + notes, context, text=render_table(part))
                            part = []
                        part.append(atom)
                    if part:
                        emit(part + notes, context, text=render_table(part))
                    continue

                if block.get("associated_table_id"):
                    index += 1
                    continue

                # Whole paragraphs are preferred over sentence boundaries.
                if self.count(block["text"]) <= maximum:
                    atoms = [{"text": block["text"], "content_type": block["content_type"],
                              "source": {"block_id": block["id"], "page": block["page"],
                                         "char_start": 0, "char_end": len(block["text"])}}]
                    if block.get("continues_block_id"):
                        atoms[0]["source"]["continues_block_id"] = block["continues_block_id"]
                else:
                    atoms = self.split_block(block, max(1, maximum - self.config["overlap_tokens"]))
                for atom in atoms:
                    candidate = buffer + [atom]
                    size = self.count(render(candidate))
                    previous = self.count(render(buffer))
                    if buffer and (size > maximum or
                                   (size > target and abs(previous-target) <= abs(size-target))):
                        previous_atoms = buffer
                        flush_buffer()
                        # Split into sentences only for overlap, preserving source offsets.
                        tail_block = previous_atoms[-1]
                        if tail_block["content_type"] not in ("table", "heading"):
                            src = tail_block["source"]
                            pseudo = {"text": tail_block["text"], "id": src["block_id"],
                                      "page": src["page"], "content_type": tail_block["content_type"]}
                            tail = self.split_block(pseudo, maximum)
                            for item in tail:
                                item["source"]["char_start"] += src["char_start"]
                                item["source"]["char_end"] += src["char_start"]
                            buffer = self.overlap(tail)
                            inherited = self.count("\n\n".join(a["text"] for a in buffer))
                        if self.count("\n\n".join(a["text"] for a in buffer+[atom])) > maximum:
                            buffer, inherited = [], 0
                    buffer.append(atom)
                index += 1
            flush_buffer()

        for page in pages:
            for block in page["blocks"]:
                if block["content_type"] == "heading":
                    flush()
                    group.clear()
                    if block["heading_level"] == 1:
                        section, subsection = block["text"], None
                        program, program_heading_id = None, None
                    else:
                        subsection = block["text"]
                    if re.match(r"^Programa\s+\d+\s*[·.-]", block["text"]):
                        program, program_heading_id = block["text"], block["id"]
                group.append(block)
        flush()
        return chunks
