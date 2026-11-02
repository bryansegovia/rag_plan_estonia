"""Frozen evidence-based labels; exact chunk recall and first-relevant MRR."""
import statistics
import time
import math

from .core import digest


def scores(expected, retrieved):
    expected = set(expected)
    if not expected:
        raise ValueError("Una pregunta evaluable necesita evidencia gold.")
    ranks = [i + 1 for i, ident in enumerate(retrieved) if ident in expected]
    return {"recall_at_5": len(expected.intersection(retrieved[:5])) / len(expected),
            "reciprocal_rank_at_5": 1 / min(ranks) if ranks and min(ranks) <= 5 else 0,
            "hit_at_5": float(bool(ranks) and min(ranks) <= 5)}


def evaluate(dataset, engine):
    if dataset["document_sha256"] != engine.document_sha or dataset["corpus_fingerprint"] != digest(engine.chunks):
        raise ValueError("Dataset de evaluación pertenece a otra versión del corpus.")
    chunks = {c["id"]: c for c in engine.chunks}
    for item in dataset["questions"]:
        for evidence in item.get("evidence", []):
            c = chunks[evidence["chunk_id"]]
            if evidence["chunk_sha256"] != c["chunk_sha256"] or evidence["quote"] not in c["text"] or not set(evidence["pages"]).issubset(c["pages"]):
                raise ValueError(f"Gold sin evidencia: {item['id']}")
            if not c["relational_eligible"]:
                raise ValueError(f"Gold no apto para recuperación segura: {item['id']}")
    engine.embedder.load()
    # A separate warmup avoids including initialization in warm query timings.
    engine.search("¿Cuál es la misión del plan?")
    rows = []
    start = time.perf_counter()
    for item in dataset["questions"]:
        response = engine.search(item["question"], relational=item.get("relational", False))
        ids = [h["chunk"]["id"] for h in response["results"]]
        row = {"id": item["id"], "question": item["question"], "category": item["category"],
               "expected_chunks": [e["chunk_id"] for e in item.get("evidence", [])],
               "retrieved": [{"id": h["chunk"]["id"], "pages": h["chunk"]["pages"], "score": h["score"]} for h in response["results"]],
               "latency_seconds": response["timing"]}
        if item["category"] != "coverage_gap":
            row.update(scores(row["expected_chunks"], ids))
            if row["hit_at_5"]:
                rank = next(i+1 for i, ident in enumerate(ids) if ident in row["expected_chunks"])
            else:
                # Full-ranking MRR is distinct from MRR@5. Only misses need
                # a second search; its cost is outside measured top-5 latency.
                vector = engine.embedder.encode([item["question"]])[0]
                all_hits = engine.store.query(vector, engine.signature, engine.document_sha, len(engine.chunks))
                rank = next((i+1 for i,h in enumerate(all_hits) if h.payload["id"] in row["expected_chunks"]), None)
            row["first_relevant_rank"] = rank
            row["reciprocal_rank"] = 1/rank if rank else 0
        else:
            row["coverage_warning_present"] = all(p in response["coverage"]["informative_images_not_extracted_pages"] for p in item["missing_pages"])
        rows.append(row)
    answerable = [r for r in rows if "recall_at_5" in r]
    latency = [r["latency_seconds"]["total_seconds"] for r in rows]
    categories = {}
    for category in sorted({r["category"] for r in answerable}):
        selected = [r for r in answerable if r["category"] == category]
        categories[category] = {"count":len(selected),
            "recall_at_5":statistics.mean(r["recall_at_5"] for r in selected),
            "mrr":statistics.mean(r["reciprocal_rank"] for r in selected),
            "mrr_at_5":statistics.mean(r["reciprocal_rank_at_5"] for r in selected)}
    return {"dataset_sha256_canonical": digest(dataset), "corpus_fingerprint": digest(engine.chunks),
            "embedding_fingerprint": engine.signature, "answerable_questions": len(answerable),
            "coverage_gap_questions": len(rows)-len(answerable),
            "recall_at_5": statistics.mean(r["recall_at_5"] for r in answerable),
            "mrr_at_5": statistics.mean(r["reciprocal_rank_at_5"] for r in answerable),
            "mrr": statistics.mean(r["reciprocal_rank"] for r in answerable),
            "hit_at_5": statistics.mean(r["hit_at_5"] for r in answerable),
            "by_category": categories,
            "warm_latency_seconds": {"min": min(latency), "max": max(latency), "mean": statistics.mean(latency),
                "median": statistics.median(latency), "p95": sorted(latency)[max(0, math.ceil(.95*len(latency))-1)]},
            "evaluation_seconds": time.perf_counter()-start, "model_load_seconds": engine.embedder.load_seconds,
            "definitions": {"recall_at_5": "mean(|top5 intersect gold| / |gold|), chunk IDs exactos",
                "mrr_at_5": "mean(1/rank primera evidencia gold entre top5; 0 si ausente)",
                "mrr": "mean(1/rank primera evidencia gold en todo el corpus elegible; 0 si ausente)",
                "labels": "Evidencia seleccionada y verificada, no relevancia exhaustiva de todos los pasajes posibles.",
                "coverage_gaps": "Fuera de Recall/MRR; se comprueba aviso, no capacidad de abstención automática."},
            "results": rows}
