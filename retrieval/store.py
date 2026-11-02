"""Qdrant adapter; vectors and payloads remain independent of model inference."""
from qdrant_client import QdrantClient, models


class QdrantStore:
    def __init__(self, config, client=None):
        self.config = config
        self.client = client or QdrantClient(url=config["url"], timeout=120)
        self.collection = config["collection"]

    def ensure(self):
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(self.collection, vectors_config=models.VectorParams(
                size=self.config["dimension"], distance=models.Distance.COSINE))
        params = self.client.get_collection(self.collection).config.params.vectors
        if not isinstance(params, models.VectorParams) or params.size != self.config["dimension"] or params.distance != models.Distance.COSINE:
            raise ValueError("Colección incompatible; use una colección nueva.")

    def records(self):
        result, offset = {}, None
        while True:
            points, offset = self.client.scroll(self.collection, limit=256, offset=offset,
                                                with_payload=True, with_vectors=False)
            result.update({str(p.id): p.payload for p in points})
            if offset is None:
                return result

    def upsert(self, points):
        if points:
            self.client.upsert(self.collection, points=[models.PointStruct(**p) for p in points], wait=True)

    def delete(self, ids):
        if ids:
            self.client.delete(self.collection, points_selector=models.PointIdsList(points=ids), wait=True)

    def query(self, vector, signature, document_sha, limit=5, page=None, program=None):
        must = [models.FieldCondition(key="_retrieval.embedding_fingerprint", match=models.MatchValue(value=signature)),
                models.FieldCondition(key="document_sha256", match=models.MatchValue(value=document_sha)),
                models.FieldCondition(key="relational_eligible", match=models.MatchValue(value=True))]
        if page is not None:
            must.append(models.FieldCondition(key="pages", match=models.MatchValue(value=page)))
        if program is not None:
            must.append(models.FieldCondition(key="program", match=models.MatchValue(value=program)))
        return self.client.query_points(self.collection, query=vector, query_filter=models.Filter(must=must),
            limit=limit, with_payload=True, search_params=models.SearchParams(exact=True)).points
