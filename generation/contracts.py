"""Wire contract and deterministic validation; no semantic classifier."""
import json

WIRE_KEYS = {"answerable", "answer", "evidence", "claims"}


def output_schema(chunk_ids):
    identifier = {"type": "string", "enum": list(chunk_ids)}
    citation = {"type": "object", "additionalProperties": False,
        "required": ["chunk_id", "quote"],
        "properties": {"chunk_id": identifier, "quote": {"type": "string"}}}
    claim = {"type": "object", "additionalProperties": False,
        "required": ["text", "citations"], "properties": {
            "text": {"type": "string"},
            "citations": {"type": "array", "minItems": 1, "items": citation}}}
    return {"type": "object", "additionalProperties": False,
        "required": ["answerable", "answer", "evidence", "claims"],
        "properties": {"answerable": {"type": "boolean"},
            "answer": {"type": ["string", "null"]},
            "evidence": {"type": "array", "maxItems": 5, "items": identifier},
            "claims": {"type": "array", "items": claim}}}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def parse_wire(text):
    def bad_constant(value):
        raise ValueError("nonfinite_json_number")
    return json.loads(text, object_pairs_hook=_object, parse_constant=bad_constant)


def validate_wire(text, payload):
    errors = []
    try:
        wire = parse_wire(text)
    except (ValueError, TypeError):
        return {"valid": False, "errors": ["invalid_json"], "output": None}
    if type(wire) is not dict or set(wire) != WIRE_KEYS:
        return {"valid": False, "errors": ["invalid_root_fields"], "output": None}
    if type(wire["answerable"]) is not bool:
        errors.append("answerable_not_boolean")
    if wire["answer"] is not None and type(wire["answer"]) is not str:
        errors.append("invalid_answer_type")
    if type(wire["evidence"]) is not list or any(type(x) is not str for x in wire["evidence"]):
        errors.append("invalid_evidence_type")
    if type(wire["claims"]) is not list:
        errors.append("invalid_claims_type")
    if errors:
        return {"valid": False, "errors": errors, "output": None}
    chunks = {c["chunk_id"]: c for c in payload["chunks"]}
    if not wire["answerable"]:
        if wire["answer"] is not None or wire["evidence"] or wire["claims"]:
            errors.append("abstention_not_complete")
    else:
        if not wire["answer"] or not wire["answer"].strip() or not wire["claims"] or not wire["evidence"]:
            errors.append("empty_accepted_answer")
    if len(wire["evidence"]) != len(set(wire["evidence"])):
        errors.append("duplicate_evidence")
    if any(ident not in chunks for ident in wire["evidence"]):
        errors.append("evidence_not_in_top5")
    used = []
    texts = []
    verified_quotes = []
    for i, claim in enumerate(wire["claims"]):
        if type(claim) is not dict or set(claim) != {"text", "citations"}:
            errors.append("invalid_claim_fields")
            continue
        if type(claim["text"]) is not str or not claim["text"].strip():
            errors.append("invalid_claim_text")
        else:
            texts.append(claim["text"])
        if type(claim["citations"]) is not list or not claim["citations"]:
            errors.append("missing_claim_citations")
            continue
        for citation in claim["citations"]:
            if type(citation) is not dict or set(citation) != {"chunk_id", "quote"}:
                errors.append("invalid_citation_fields")
                continue
            ident, quote = citation["chunk_id"], citation["quote"]
            if type(ident) is not str or ident not in chunks:
                errors.append("citation_not_in_top5")
                continue
            if ident not in used:
                used.append(ident)
            if type(quote) is not str or not quote.strip():
                errors.append("empty_or_invalid_quote")
            elif quote not in chunks[ident]["text"]:
                errors.append("quote_not_literal_substring")
            else:
                source = chunks[ident]["text"]
                offsets = []
                start = 0
                while (start := source.find(quote, start)) != -1:
                    offsets.append({"start": start, "end": start + len(quote)})
                    start += 1
                verified_quotes.append({"claim_index": i, "chunk_id": ident,
                    "chunk_sha256": chunks[ident]["chunk_sha256"], "occurrences": offsets})
    if used != wire["evidence"]:
        errors.append("evidence_citation_union_mismatch")
    if wire["answerable"] and wire["answer"] != "\n".join(texts):
        errors.append("answer_claims_mismatch")
    if errors:
        return {"valid": False, "errors": sorted(set(errors)), "output": None,
                "semantic_support_verified": False}
    # Pages never come from the model. Multipage citations retain full provenance.
    pages = sorted({p for ident in used for p in chunks[ident]["pages"]})
    return {"valid": True, "errors": [], "output": dict(wire, pages=pages),
            "verified_quotes": verified_quotes, "semantic_support_verified": False,
            "page_policy": "Union of original pages of cited chunks; not exact per-claim page localization."}
