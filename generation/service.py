"""Read-only context construction and stateless generation orchestration."""
from typing import Protocol

from retrieval.core import ROOT, digest
from .contracts import output_schema, validate_wire


class GenerationProvider(Protocol):
    def generate(self, model, payload, system_prompt, schema): ...


def system_prompt():
    return (ROOT / "generation/system_prompt.txt").read_text(encoding="utf-8")


def make_payload(question, retrieval, original_chunks):
    if retrieval["question"] != question or retrieval["top_k"] != 5:
        raise ValueError("Question or Top-5 contract mismatch.")
    by_id = {c["id"]: c for c in original_chunks}
    hits = retrieval["results"]
    if len(hits) > 5:
        raise ValueError("More than five chunks received.")
    seen = set()
    projected = []
    for hit in hits:
        chunk = hit["chunk"]
        original = by_id.get(chunk.get("id"))
        if original is None or {k: v for k, v in chunk.items() if k != "_retrieval"} != original:
            raise ValueError("Source integrity/provenance mismatch.")
        if not chunk["relational_eligible"] or chunk["id"] in seen:
            raise ValueError("Ineligible or duplicate chunk.")
        seen.add(chunk["id"])
        projected.append({"chunk_id": chunk["id"], **{k: chunk[k] for k in (
            "chunk_sha256", "text", "pages", "section", "subsection", "program",
            "relational_eligible", "warnings", "coverage_limitations")}})
    return {"schema_version": "phase3.v1", "question": question,
        "document": {"name": original_chunks[0]["document"],
                     "sha256": original_chunks[0]["document_sha256"]},
        "coverage": {"missing_visual_pages": retrieval["coverage"]["informative_images_not_extracted_pages"],
                     "limitations": [retrieval["coverage"]["notice"]]},
        "chunks": projected}


def generate_once(provider: GenerationProvider, model, payload):
    if not payload["chunks"]:
        return {"status": "objective_abstention", "reason": "no_eligible_chunks",
                "validation": {"valid": True, "errors": [], "output": {
                    "answerable": False, "answer": None, "evidence": [], "claims": [], "pages": []}}}
    response = provider.generate(model, payload, system_prompt(),
                                 output_schema([c["chunk_id"] for c in payload["chunks"]]))
    if response["status"] != "ok":
        return response
    if response.get("finish_reason") != "STOP":
        return dict(response, status="structured_output_error",
                    validation={"valid": False, "errors": ["incomplete_or_blocked_generation"], "output": None})
    validation = validate_wire(response["raw_text"], payload)
    return dict(response, status="ok" if validation["valid"] else "validation_error", validation=validation)
