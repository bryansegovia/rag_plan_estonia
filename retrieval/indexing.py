"""Idempotent document synchronization and content-addressed vector cache."""
import json
import math
import time

from .core import ROOT, digest, embedding_text, fingerprint, point_id, write_json


def validate_vector(vector, dimension):
    if len(vector) != dimension or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vector) or not any(vector):
        raise ValueError("Embedding inválido: dimensión, valores no finitos o vector cero.")


def index_chunks(chunks, config, store, embedder):
    start = time.perf_counter()
    signature = fingerprint(config)
    store.ensure()
    existing = store.records()
    if any(p.get("_retrieval", {}).get("embedding_fingerprint") != signature for p in existing.values()):
        raise ValueError("Modelo/configuración incompatible con puntos existentes. Cree otra colección.")
    document = chunks[0]["document_sha256"]
    if any(p.get("document_sha256") != document for p in existing.values()):
        raise ValueError("La colección está dedicada a otro documento.")
    expected, pending, unchanged = {}, [], 0
    for chunk in chunks:
        ident = point_id(chunk)
        input_text = embedding_text(chunk)
        input_hash = digest(input_text)
        meta = {"embedding_fingerprint": signature, "embedding_input_sha256": input_hash,
                "payload_sha256": digest(chunk)}
        payload = dict(chunk, _retrieval=meta)
        expected[ident] = payload
        if existing.get(ident) == payload:
            unchanged += 1
        else:
            pending.append((ident, payload, input_text))
    cache = ROOT / config["vector_cache"] / signature
    cache.mkdir(parents=True, exist_ok=True)
    encoded, cached, encode_seconds, upsert_seconds = 0, 0, 0.0, 0.0
    for offset in range(0, len(pending), config["batch_size"]):
        batch = pending[offset:offset + config["batch_size"]]
        vectors, missing = {}, []
        for ident, payload, text in batch:
            path = cache / (payload["_retrieval"]["embedding_input_sha256"] + ".json")
            if path.exists():
                vector = json.loads(path.read_text())
                validate_vector(vector, config["dimension"])
                vectors[ident] = vector
                cached += 1
            else:
                missing.append((ident, path, text))
        if missing:
            before = time.perf_counter()
            values = embedder.encode([x[2] for x in missing])
            encode_seconds += time.perf_counter() - before
            if len(values) != len(missing):
                raise ValueError("El proveedor no devolvió un vector por texto.")
            for (ident, path, _), vector in zip(missing, values):
                validate_vector(vector, config["dimension"])
                vectors[ident] = vector
                temporary = path.with_suffix(".tmp")
                write_json(temporary, vector)
                temporary.replace(path)
                encoded += 1
        before = time.perf_counter()
        store.upsert([{"id": ident, "vector": vectors[ident], "payload": payload} for ident, payload, _ in batch])
        upsert_seconds += time.perf_counter() - before
        print(f"Indexados {min(offset + len(batch), len(pending))}/{len(pending)}", flush=True)
    # Delete obsolete document points only after all replacements succeeded.
    stale = sorted(set(existing) - set(expected))
    store.delete(stale)
    actual = store.records()
    if actual != expected:
        raise ValueError("La verificación final de metadatos no coincide con el corpus.")
    return {"chunks": len(chunks), "upserted": len(pending), "unchanged": unchanged,
            "deleted": len(stale), "encoded": encoded, "cached": cached,
            "embedding_fingerprint": signature, "document_sha256": document,
            "corpus_fingerprint": digest(chunks), "model": config["model"], "revision": config["revision"],
            "dimension": config["dimension"], "model_load_seconds": embedder.load_seconds,
            "embedding_seconds_including_model_load": encode_seconds,
            "upsert_seconds": upsert_seconds, "total_seconds": time.perf_counter() - start,
            "max_model_tokens_observed": embedder.max_observed_tokens,
            "payload_roundtrip_verified": True}
