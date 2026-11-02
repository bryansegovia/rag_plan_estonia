"""Deterministic identities and lossless corpus loading (no Phase 1 mutations)."""
import hashlib
import json
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def load_config(path="config/retrieval.json"):
    config = json.loads((ROOT / path).read_text(encoding="utf-8"))
    if config["embedding_template"] != "context-v1":
        raise ValueError("Plantilla no implementada; se requiere context-v1.")
    if any(type(config[k]) is not int or config[k] <= 0 for k in ("dimension", "batch_size", "threads", "max_sequence_length")):
        raise ValueError("Dimensión, batch, threads y ventana deben ser enteros positivos.")
    return config


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fingerprint(config):
    return digest({k: config[k] for k in ("model", "revision", "dimension",
                  "max_sequence_length", "embedding_template")} | {"normalize": True, "distance": "Cosine"})


def embedding_text(chunk):
    context = [chunk.get(k) for k in ("section", "subsection", "program") if chunk.get(k)]
    return "\n".join(dict.fromkeys(context)) + "\n\n" + chunk["text"]


def point_id(chunk):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk["document_sha256"] + ":" + chunk["id"]))


def load_chunks(path):
    chunks = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not chunks:
        raise ValueError("El corpus está vacío; no se sincronizará la colección.")
    seen = set()
    for c in chunks:
        if not c["text"].strip() or not c["pages"] or type(c["relational_eligible"]) is not bool:
            raise ValueError(f"Chunk inválido: {c['id']}")
        if c["pages"] != sorted({s["page"] for s in c["source_spans"]}):
            raise ValueError(f"Procedencia inconsistente: {c['id']}")
        expected = digest({k: c[k] for k in ("document_sha256", "text", "section", "subsection",
                          "program", "program_heading_id", "source_spans")})
        if c["chunk_sha256"] != expected:
            raise ValueError(f"Hash de Fase 1 inválido: {c['id']}")
        identity = point_id(c)
        if identity in seen:
            raise ValueError(f"ID duplicado: {c['id']}")
        seen.add(identity)
    if len({c["document_sha256"] for c in chunks}) != 1:
        raise ValueError("La sincronización acepta un documento por ejecución.")
    return chunks
