"""Only retrieval: similarity scores are not factual confidence or answers."""
import time

from .core import ROOT, fingerprint, load_chunks, point_id
from .indexing import validate_vector
import json


class SearchEngine:
    def __init__(self, config, store, embedder):
        self.config, self.store, self.embedder = config, store, embedder
        self.chunks = load_chunks(ROOT / config["source"])
        self.document_sha = self.chunks[0]["document_sha256"]
        self.signature = fingerprint(config)
        # Fail on partial, outdated or mixed indexing rather than silently search it.
        actual = store.records()
        expected = {point_id(c): c for c in self.chunks}
        if set(actual) != set(expected):
            raise ValueError("Índice incompleto/desactualizado; ejecute index.")
        for ident, chunk in expected.items():
            payload = actual[ident]
            if payload.get("_retrieval", {}).get("embedding_fingerprint") != self.signature or {k: v for k, v in payload.items() if k != "_retrieval"} != chunk:
                raise ValueError("Metadatos o modelo desactualizados; ejecute index.")
        quality = json.loads((ROOT / config["coverage_metrics"]).read_text(encoding="utf-8"))
        if quality["document_sha256"] != self.document_sha:
            raise ValueError("Informe de cobertura pertenece a otro PDF.")
        self.coverage = {"informative_images_not_extracted_pages": quality["corpus"]["informative_images_not_extracted_pages"],
            "pages_without_native_text": quality["corpus"]["pages_without_extractable_text"],
            "excluded_relational_chunks": sum(not c["relational_eligible"] for c in self.chunks),
            "notice": "Datos de imágenes incompletos (pp.7,9,10); diacríticos nativos degradados. La similitud no confirma una respuesta. No se genera texto ni se infieren valores faltantes."}

    def search(self, question, top_k=5, page=None, program=None, relational=False):
        if not question.strip() or len(question) > 10000 or not 1 <= top_k <= 100:
            raise ValueError("Pregunta vacía/larga o top-k fuera de 1..100.")
        start = time.perf_counter()
        vector = self.embedder.encode([question])[0]
        validate_vector(vector, self.config["dimension"])
        embedded = time.perf_counter()
        hits = self.store.query(vector, self.signature, self.document_sha, top_k, page, program)
        finished = time.perf_counter()
        return {"question": question, "top_k": top_k, "relational_query": relational,
            "filter_policy": "relational_eligible=true para todas las consultas",
            "coverage": self.coverage, "timing": {"embedding_seconds": embedded-start,
                "qdrant_seconds": finished-embedded, "total_seconds": finished-start},
            "results": [{"rank": i+1, "score": h.score, "chunk": h.payload} for i, h in enumerate(hits)]}
