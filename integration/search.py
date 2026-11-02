"""Local hybrid retrieval and reranking, with only ten passages sent to Gemini."""
import re
from retrieval.optimized import OptimizedEngine
from retrieval.lexical import tokens


def is_overview(question):
    return bool(re.search(r'qué\s+(?:propone|plantea|propuestas|servicios)|cuáles\s+son\s+las\s+propuestas', question, re.I))


def diverse_programs(hits, top_k):
    """Cover distinct verified program headings for broad, explicitly scoped queries."""
    chosen, programs = set(), set()
    for hit in hits:
        program = hit['chunk'].get('program')
        if program and program not in programs and len(chosen) < top_k:
            programs.add(program)
            # An overview representative should not be just a slogan/heading.
            substantive = [h for h in hits if h['chunk'].get('program') == program
                           and len(h['chunk'].get('text', '').split()) >= 40]
            chosen.add((substantive[0] if substantive else hit)['chunk']['id'])
    for hit in hits:
        if len(chosen) >= top_k:
            break
        chosen.add(hit['chunk']['id'])
    return [hit for hit in hits if hit['chunk']['id'] in chosen]


def municipal_axis_scope(question, chunks):
    """Use explicit, bounded axis headings, never hand-picked pages or programs."""
    terms = set(tokens(question))
    if not is_overview(question):
        return None, []
    names = {tuple(tokens(c.get('subsection') or '')[1:])
             for c in chunks if (c.get('subsection') or '').upper().startswith('EJE ')}
    sections = {c['section'] for c in chunks if (c.get('subsection') or '').upper().startswith('EJE ')}
    focused = set(tokens(focus_question(question)))
    municipal = bool(terms.intersection({'municipal', 'municipales', 'municipio'}))
    def stems(words):
        return {re.sub(r'(?:ciones|cion|r)$', '', word) if len(word) > 7 else word for word in words}
    boundaries = []
    for index, chunk in enumerate(chunks):
        if chunk['section'] not in sections:
            continue
        title = chunk.get('subsection') or ''
        normalized = tuple(tokens(title))
        label = normalized[1:] if title.upper().startswith('EJE ') else normalized
        if label in names and (not boundaries or boundaries[-1][1] != label):
            boundaries.append((index, label, title))
        elif title.isupper() and not title.upper().startswith('EJE '):
            # Explicit structural headings close an axis, including its later
            # continuation, rather than leaking into territorial chapters.
            boundaries.append((index, (), title))
    selected, headings = [], []
    # Last unbounded section is deliberately not inferred.
    for (start, label, title), (end, _, _) in zip(boundaries, boundaries[1:]):
        if label and stems(label) <= stems(terms) and (municipal or stems(label) == stems(focused)):
            selected.extend(c for c in chunks[start + 1:end] if c['relational_eligible'])
            headings.append(title)
    return ', '.join(headings) or None, selected


def axis_context(chunks, selected):
    """Attach exact heading provenance; do not synthesize factual evidence."""
    wanted = {c['id'] for c in selected}
    names = {tuple(tokens(c.get('subsection') or '')[1:])
             for c in chunks if (c.get('subsection') or '').upper().startswith('EJE ')}
    active = None
    result = []
    for chunk in chunks:
        title = chunk.get('subsection') or ''
        words = tuple(tokens(title))
        label = words[1:] if title.upper().startswith('EJE ') else words
        if label in names:
            active = chunk
        elif title.isupper() or (active and chunk['section'] != active['section']):
            active = None
        if chunk['id'] in wanted and active:
            result.append({'chunk_id': chunk['id'], 'axis_heading': {
                'chunk_id': active['id'], 'text': active['text'], 'pages': active['pages'],
                'chunk_sha256': active['chunk_sha256']},
                'purpose': 'verified_document_structure_not_additional_factual_evidence'})
    return result


def focus_question(question):
    # Remove source/interaction boilerplate only, never domain entities or conditions.
    match = re.match(r'^\s*¿?\s*qué\s+(?:propone|plantea|dice|establece)\s+(?:el\s+)?plan\s+estonia\s+(?:sobre|acerca de|para)\s+(.+?)\??\s*$', question, re.I)
    if match:
        return match[1].strip()
    match = re.match(r'^\s*¿?\s*(?:qué|cuáles son las)\s+propuestas\s+de\s+(.+?)\s+(?:incluye el|del)\s+plan\s+estonia\??\s*$', question, re.I)
    return match[1].strip() if match else question


class RelevantEngine:
    def __init__(self, baseline, cfg):
        self.base = baseline
        self.engine = OptimizedEngine(baseline, {**cfg, 'candidate_count': 50}, 'hybrid_rerank')
        self.engine.reranker.load()
        self.document_sha, self.coverage = baseline.document_sha, baseline.coverage

    def search(self, question, top_k=10):
        focused = focus_question(question)
        # Long questions remain supported by the original embedder without truncation.
        reranker = self.engine.reranker
        if len(reranker.tokenizer.encode(focused, add_special_tokens=False)) > 128:
            return {**self.base.search(question, top_k=top_k), 'strategy': 'dense_long_question'}
        heading, scoped = municipal_axis_scope(question, self.base.chunks)
        if heading and len(scoped) >= top_k:
            rerank_question = 'Propuestas e intervenciones: ' + focused
            hits = diverse_programs(reranker.rerank(rerank_question, [{'chunk': c, 'score': 0} for c in scoped]), top_k)
            return {'question': question, 'retrieval_question': focused, 'top_k': top_k,
                'strategy': 'verified_axis_scope_local_rerank', 'scope_heading': heading,
                'document_scope': axis_context(self.base.chunks, [h['chunk'] for h in hits]),
                'coverage': self.coverage, 'results': [dict(h, rank=i + 1) for i, h in enumerate(hits)]}
        result = self.engine.search(focused, top_k=top_k)
        return {**result, 'question': question, 'retrieval_question': focused}
