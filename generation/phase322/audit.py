"""Offline structural artifact audit. Does not adjudicate semantic support."""
from copy import deepcopy
from generation.evaluation import verify, manifest
from generation.phase32.evidence_catalog import resolve
from generation.phase321.citation_context import context
from .service import BASE, read
from .projection import project
from .integrity import check
from retrieval.core import ROOT, write_json


def audit():
    verify(BASE/'frozen_manifest.json');verify(BASE/'prepared_manifest.json')
    historical = check('historical_integrity_after_generation.json')
    errors = []
    quotes = tables = parents = projected = 0
    for case in read(BASE/'cases.json')['cases']:
        folder = BASE/'cases'/case['id']
        original = read(folder/'historical_input.json')
        catalog = read(folder/'evidence_catalog.json')
        previous = ROOT/'data/phase321/cases'/case['id']
        for name in ['historical_input.json','historical_retrieval.json','evidence_catalog.json','stage1/input.json']:
            if (folder/name).read_bytes() != (previous/name).read_bytes():
                errors.append({'id':case['id'],'error':'historical_context_changed','file':name})
        result = read(folder/'result.json')
        if result['stage1_status'] == 'ok':
            verify(folder/'requirements_manifest.json')
            source = read(folder/'requirements_stage1.json')
            projection = read(folder/'requirements.json')
            projected += 1
            if project(source) != projection or read(folder/'stage2/input.json')['requirements'] != projection['requirements']:
                errors.append({'id':case['id'],'error':'projection_mismatch'})
        output = result['public_output']
        if not output:continue
        expected = '\n'.join(c['text'] for c in output['claims']) if output['answerable'] else None
        if output['answer'] != expected:
            errors.append({'id':case['id'],'error':'renderer_changed_answer'})
        for claim in output['claims']:
            for citation in claim['citations']:
                quotes += 1
                ref = {k:citation[k] for k in ['chunk_id','evidence_id']}
                resolved = resolve(ref,original,catalog)
                actual = deepcopy(citation); additional = actual.pop('citation_context')
                if actual != resolved or additional != context(resolved):
                    errors.append({'id':case['id'],'error':'quote_table_or_narrative_context_mismatch'})
                tables += resolved['table_context']['status'] == 'verified_structure'
                parents += len(additional['parents'])
    value = dict(historical_integrity=historical, projection_checks=projected,
                 quote_checks=quotes, verified_table_citations=tables, parent_spans=parents,
                 errors=errors, all_passed=not errors and historical['all_unchanged'])
    write_json(BASE/'artifact_integrity.json',value)
    print(value)
    if errors:raise SystemExit(1)
    return value


if __name__=='__main__':audit()
