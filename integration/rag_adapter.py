"""One serial owner of the local hybrid Top10 / two-stage pipeline."""
import hashlib
import json
import re
from pathlib import Path

from retrieval.core import ROOT, load_config, write_json

RUNTIME = ROOT / 'tmp/local-app/rag'
CANDIDATE = 'RAG_PLAN_ESTONIA_V1_LOCAL_HYBRID_TOP10_V2'
TOP_K = 10


class RagError(RuntimeError):
    def __init__(self, code, http_status=503):
        self.code, self.http_status = code, http_status
        super().__init__(code)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def verify_candidate():
    manifest = read(ROOT / 'data/reserved_eval_v2/candidate_pipeline_manifest.json')
    for name, expected in manifest['source_sha256'].items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RagError('CANDIDATE_INTEGRITY_ERROR')


def build_catalog(original):
    """Reuse the five-chunk builder on consecutive groups, preserving rank."""
    from generation.phase323.evidence_catalog import build

    if len(original['chunks']) != TOP_K:
        raise ValueError('Unexpected chunk count')
    catalogs = [build({**original, 'chunks': original['chunks'][i:i + 5]})
                for i in range(0, TOP_K, 5)]
    return {**catalogs[0], 'units': [unit for catalog in catalogs for unit in catalog['units']]}


def envelope(request_id, status, *, output=None, error_code=None, chunks=None, question=''):
    result = dict(status=status, answerable=None, answer=None, claims=[],
                  citations=[], physical_pages=[], error_code=error_code, request_id=request_id)
    if output is None:
        return result
    result['answerable'] = output['answerable']
    if not output['answerable']:
        result['status'] = 'abstained'
        return result
    result.update(status='answered', answer=output['answer'], physical_pages=output['pages'])
    citations = {}
    pages_by_chunk = {c['chunk_id']: c['pages'] for c in chunks or []}
    for claim in output['claims']:
        ids = []
        for citation in claim['citations']:
            identity = [CANDIDATE] + [citation[k] for k in ('chunk_id', 'evidence_id', 'start', 'end')]
            cid = hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
            citations[cid] = {**citation, 'citation_id': cid, 'physical_pages': pages_by_chunk[citation['chunk_id']]}
            ids.append(cid)
        result['claims'].append({**{k: v for k, v in claim.items() if k != 'citations'}, 'citation_ids': ids})
    result['citations'] = list(citations.values())
    from integration.presentation import present
    from integration.search import is_overview
    result.update(present(output['claims'], chunks, is_overview(question)))
    return result


class RagAdapter:
    def __init__(self):
        # Importing does not run benchmark prepare/run functions.
        from experiments import phase43r_recovery as recovery
        from experiments.phase43_top20_e2e import index_snapshot
        from generation.phase323 import service as transport
        from retrieval.embeddings import LocalEmbedder
        from retrieval.search import SearchEngine
        from retrieval.store import QdrantStore

        verify_candidate()
        expected = read(ROOT / 'data/reserved_eval_v2/freeze2_index_after.json')
        actual = index_snapshot()
        if any(actual[k] != expected[k] for k in ('count', 'vectors_and_payload_sha256')):
            raise RagError('CANDIDATE_INTEGRITY_ERROR')
        cfg = load_config()
        self.store = QdrantStore(cfg)
        self.embedder = LocalEmbedder(cfg)
        from integration.search import RelevantEngine
        baseline = SearchEngine(cfg, self.store, self.embedder)
        self.engine = RelevantEngine(baseline, read(ROOT / "config/optimization.json"))
        self.embedder.load()
        self.cfg = read(ROOT / 'config/generation_phase324_rerun.json')
        RUNTIME.mkdir(parents=True, exist_ok=True)
        # Persistent runtime ledger and reservations; restarting never resets the cap.
        recovery.BASE = transport.BASE = RUNTIME
        self.provider = recovery.PacedProvider(self.cfg)
        try:
            self.provider.discover(RUNTIME / 'model_availability.json')
            if self.cfg['model'] not in self.provider.discovered:
                raise RagError('GENERATION_UNAVAILABLE')
        except Exception:
            self.provider.close()
            raise RagError('GENERATION_UNAVAILABLE') from None
        self.runner = transport.StageRunner(self.provider, self.cfg)

    def ask(self, question, request_id):
        from experiments import phase43r_recovery as recovery
        from generation.phase323.requirements import payload as question_payload
        from generation.phase323.contracts import requirements_schema
        from generation.phase323.projection import project
        from generation.phase323.evidence_catalog import resolve
        from generation.phase321.citation_context import context
        from generation.phase324_presentation.requirements import requirements
        from generation.phase324_rerun.contracts import grounding_schema
        from integration.grounding_transport import transport_schema, validate as validate_transport

        verify_candidate()
        folder = RUNTIME / 'cases' / request_id
        write_json(folder / 'runtime_policy.json', {
            'candidate': CANDIDATE, 'top_k_sent_to_generation': TOP_K,
            'retrieval': 'hybrid_rerank_local_50_candidates',
            'grounding_prompt_sha256': hashlib.sha256((ROOT / 'integration/grounding_prompt.txt').read_bytes()).hexdigest(),
            'transport_sha256': hashlib.sha256((ROOT / 'integration/grounding_transport.py').read_bytes()).hexdigest()})
        try:
            retrieved = self.engine.search(question, top_k=TOP_K)
        except Exception:
            raise RagError('RETRIEVAL_UNAVAILABLE') from None
        chunks = []
        for row in retrieved['results']:
            c = row['chunk']
            chunks.append({**{k: c[k] for k in ('chunk_sha256', 'text', 'section', 'subsection',
                'program', 'relational_eligible', 'warnings', 'coverage_limitations', 'pages')}, 'chunk_id': c['id']})
        if len(chunks) != TOP_K:
            raise RagError('RETRIEVAL_UNAVAILABLE')
        original = dict(schema_version='phase3.v1', question=question,
            document={'name': 'PlanEstonia.pdf', 'title': 'Plan Estonia para Quito', 'sha256': self.engine.document_sha},
            coverage={'missing_visual_pages': self.engine.coverage['informative_images_not_extracted_pages'],
                      'limitations': [self.engine.coverage['notice']]}, chunks=chunks)
        original['document_scope'] = retrieved.get('document_scope', [])
        from integration.catalog import refine
        catalog = refine(build_catalog(original))
        contexts = []
        for unit in catalog['units']:
            structural = context(resolve({k: unit[k] for k in ('chunk_id', 'evidence_id')}, original, catalog))
            contexts.append({'evidence_id': unit['evidence_id'], 'status': structural['status'],
                'parents': [{k: p[k] for k in ('role', 'text', 'page', 'block_id')} for p in structural.get('parents', [])]})
        for name, data in [('input', original), ('retrieval', retrieved), ('evidence_catalog', catalog), ('citation_contexts', contexts)]:
            write_json(folder / (name + '.json'), data)
        p1 = question_payload(question)
        self.provider.folder = folder / 'stage1_transport'
        r1 = self.runner.stage(folder, 'stage1', p1,
            (ROOT / 'generation/prompts/phase324_rerun_requirements.txt').read_text(encoding='utf-8'),
            requirements_schema([s['segment_id'] for s in p1['question_segments']]), lambda raw: requirements(raw, p1))
        self.check_stage(r1)
        projection = project(r1['validation']['output'])
        write_json(folder / 'requirements_stage1.json', r1['validation']['output'])
        write_json(folder / 'requirements_projection.json', projection)
        payload = {'schema_version': 'phase324.context.v1', **{k: original[k] for k in ('question', 'document', 'coverage', 'chunks')},
            'document_scope': original['document_scope'],
            'requirements': projection['requirements'], 'evidence_catalog': catalog, 'citation_contexts': contexts}
        schema = grounding_schema([r['requirement_id'] for r in projection['requirements']],
            [c['chunk_id'] for c in chunks], [u['evidence_id'] for u in catalog['units']])
        from integration.search import is_overview
        overview = is_overview(question)
        coverage_chunks = [c['chunk_id'] for c in chunks] if overview else None
        self.provider.folder = folder / 'stage2_transport'
        r2 = self.runner.stage(folder, 'stage2', payload,
            (ROOT / 'integration/grounding_prompt.txt').read_text(encoding='utf-8'), transport_schema(schema, coverage_chunks),
            lambda raw: validate_transport(raw, schema, projection, original, catalog, coverage_chunks))
        self.check_stage(r2)
        output = recovery.public(r2['validation'], original, catalog)
        write_json(folder / 'public_output.json', output)
        return envelope(request_id, 'answered', output=output, chunks=chunks, question=question)

    @staticmethod
    def check_stage(stage):
        if stage['status'] == 'ok':
            return
        if stage['status'] == 'validation_error':
            raise RagError('RAG_CONTRACT_FAILURE', 502)
        if stage['status'] == 'structured_output_error':
            raise RagError('RAG_STRUCTURED_OUTPUT_ERROR', 502)
        code = (stage.get('error') or {}).get('code')
        message = re.sub(r'[^a-z0-9]', '', str((stage.get('error') or {}).get('message', '')).lower())
        if str(code) == '429' and any(marker in message for marker in ('perday', 'daily', 'dailyquota')):
            raise RagError('GEMINI_DAILY_QUOTA_EXHAUSTED', 503)
        if str(code) == '429':
            raise RagError('GEMINI_QUOTA_EXHAUSTED', 503)
        raise RagError({429: 'GEMINI_QUOTA_EXHAUSTED', 503: 'GEMINI_UNAVAILABLE',
            401: 'GENERATION_UNAVAILABLE', 403: 'GENERATION_UNAVAILABLE'}.get(code, 'GENERATION_UNAVAILABLE'))

    def close(self):
        self.provider.close()
        self.store.client.close()
