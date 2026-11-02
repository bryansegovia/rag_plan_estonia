"""Offline integrity, focused comparisons and final diagnostic summary."""
import hashlib
from retrieval.core import ROOT, write_json
from generation.table_citations import sources
from generation.evaluation import verify
from .service import BASE, read
from .report import report


def main():
    verify(BASE/'frozen_manifest.json');verify(BASE/'prepared_manifest.json')
    report()
    originals,blocks=sources()
    metrics=read(BASE/'metrics.json')
    review=read(BASE/'adjudication.json')['cases']
    before=read(BASE/'protected_before.json')
    changed=[name for name,digest in before.items() if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
    integrity={'protected_count':len(before),'changed_or_missing':changed,'all_unchanged':not changed}
    write_json(BASE/'historical_integrity.json',integrity)
    checked=parents=tables=0
    failures=[];deltas=[]
    for case in read(BASE/'cases.json')['cases']:
        folder=BASE/'cases'/case['id'];out=read(folder/'public_output.json')
        previous=read(ROOT/'data/phase32/cases'/case['id']/'public_output.json')
        if (out or {}).get('answerable') != (previous or {}).get('answerable'):
            deltas.append({'id':case['id'],'previous':(previous or {}).get('answerable'),'current':(out or {}).get('answerable'),'gold_disputed':case['gold_disputed']})
        if not out:continue
        assert out['answer'] == ('\n'.join(c['text'] for c in out['claims']) if out['answerable'] else None)
        for claim in out['claims']:
            for cite in claim['citations']:
                checked+=1
                c=originals[cite['chunk_id']]
                if c['text'][cite['start']:cite['end']]!=cite['quote']:failures.append(case['id'])
                tables+=cite['table_context']['status']=='verified_structure'
                for parent in cite['citation_context']['parents']:
                    parents+=1;b=blocks[parent['block_id']]
                    if b['text'][parent['start']:parent['end']]!=parent['text'] or b['page']!=parent['page']:failures.append(case['id'])
    focus=[]
    for row in read(BASE/'historical_context_replay.json'):
        cid=row['id'];idx=row['claim_index']
        out=read(BASE/'cases'/cid/'public_output.json')
        focus.append(dict(id=cid,old_claim_index=idx,historical_context=row['contexts'],current_claims=out['claims'] if out else [],review=review[cid]))
    units=[]
    for cid in ['smoke--partial_compound-08','phase31--figures_units_dates-02']:
        units.append(dict(id=cid,question=read(BASE/'cases'/cid/'historical_input.json')['question'],previous=read(ROOT/'data/phase32/cases'/cid/'requirements.json'),current=read(BASE/'cases'/cid/'requirements.json'),review=review[cid]))
    summary={'matrix_undisputed':metrics['public_decisions_undisputed'],'claims_supported':metrics['visible_claim_support'],
        'autonomous_context':metrics['citation_context_complete'],'citation_integrity':{'quotes':checked,'table_citations':tables,'parent_spans':parents,'failures':failures},
        'decision_changes_vs_phase32':deltas,'unit_cases':units,'eight_context_cases':focus,
        'historical_replay':{'previous_complete_claims':11,'claims':19,'resolved_missing_context':7,'remaining_limitation':'smoke--multichunk-09: verified structural heading does not itself identify transportation domain; no earlier non-parent heading inferred'},
        'production_approved':False,'independent_benchmark_run':False}
    write_json(BASE/'hardening_summary.json',summary)
    print({'integrity':integrity,'quote_count':checked,'context_rate':metrics['citation_context_complete'],'decision_changes':deltas})
    if changed or failures:raise SystemExit(1)

if __name__=='__main__':main()
