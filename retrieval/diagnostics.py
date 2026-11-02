"""Conservative evidence diagnostics, never score-based factual certification."""
from .lexical import tokens


def diagnose(question,hits,coverage,page=None,evidence_kind='text',required_terms=()):
    reasons=[]
    if not hits:
        reasons.append('no_eligible_results')
    if evidence_kind=='visual' and page in coverage['informative_images_not_extracted_pages']:
        reasons.append('requested_visual_data_not_ingested')
    available=set(t for h in hits for t in tokens(h['chunk']['text']))
    missing=[term for term in required_terms if not set(tokens(term)).issubset(available)]
    if missing:
        reasons.append('required_terms_missing_from_retrieved_text')
    overlap=set(tokens(question)).intersection(available)
    return {'status':'insufficient' if reasons else 'unverified',
        'reasons':reasons or ['retrieval_does_not_establish_answer_sufficiency'],
        'missing_required_terms':missing,'lexical_support_terms':sorted(overlap),
        'lexical_support_absent':not bool(overlap),
        'coverage_incomplete_pages':coverage['informative_images_not_extracted_pages'],
        'excluded_relational_chunks':coverage['excluded_relational_chunks'],
        'notice':'No se certifica suficiencia, verdad ni ausencia de respuesta mediante scores. Revisar los pasajes; los términos presentes tampoco prueban una asociación.'}
