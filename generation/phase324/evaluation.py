"""Offline collection and label comparison, never imported by generation."""
import json
import math
import statistics
from pathlib import Path
from .service import BASE, ROOT, read


def distribution(values):
    return {'n':len(values),'sum':sum(values),'mean':statistics.mean(values) if values else None,
            'p95':sorted(values)[math.ceil(.95*len(values))-1] if values else None}


def collect():
    cases=[];attempts=[]
    for meta in read(BASE/'cases.json')['cases']:
        folder=BASE/'cases'/meta['id'];result=read(folder/'result.json')
        stages={s:read(folder/s/'result.json') if (folder/s/'result.json').exists() else None for s in ['stage1','stage2']}
        case={**meta,**result,'question':read(folder/'input.json')['question'],
              'original_input':read(folder/'input.json'),'evidence_catalog':read(folder/'evidence_catalog.json'),
              'requirements_projection':read(folder/'requirements_projection.json') if (folder/'requirements_projection.json').exists() else None,
              'stages':stages,'stage_inputs':{s:read(folder/s/'input.json') if (folder/s/'input.json').exists() else None for s in stages},
              'answerable':result['public_output']['answerable'] if result['public_output'] else None}
        cases.append(case)
        for s in stages:
            for p in sorted((folder/s/'attempts').glob('*/result.json')):
                attempts.append({'id':meta['id'],'stage':s,'attempt':p.parent.name,**read(p)})
    return cases,attempts


def metrics(cases,attempts):
    # Read all evaluation labels only here, after generation has finished.
    gold={g['id']:g for g in read(ROOT/'data/reserved_eval_v1/gold.json')['gold']}
    adjudication={b['id']:b for b in read(ROOT/'data/reserved_eval_v1/b_adjudication.json')['cases']}
    suites={}
    for suite in ['historical27','reserved_v1_regression']:
        rows=[c for c in cases if c['suite']==suite];matrix={k:0 for k in ['TA','FA','FR','TR']}
        disputed=[];nonevaluable=[];false_accepts=[];false_rejects=[]
        for c in rows:
            if c.get('gold_disputed'):disputed.append(c['id']);continue
            if c['answerable'] is None:nonevaluable.append(c['id']);continue
            B=c['historical_B'] if suite=='historical27' else adjudication[c['id']]['B']
            key=('TA' if c['answerable'] else 'FR') if B else ('FA' if c['answerable'] else 'TR')
            matrix[key]+=1
            if key=='FA':false_accepts.append(c['id'])
            if key=='FR':false_rejects.append(c['id'])
        stages={s:[c['stages'][s] for c in rows if c['stages'][s]] for s in ['stage1','stage2']}
        selected_attempts=[a for a in attempts if any(c['id']==a['id'] for c in rows)]
        keys=['prompt_token_count','candidates_token_count','thoughts_token_count','total_token_count']
        tokens={s:{k:sum((r['tokens_reported'].get(k) or 0) for r in ss) for k in keys} for s,ss in stages.items()}
        tokens['total']={k:sum(tokens[s][k] for s in stages) for k in keys}
        accepted=[c for c in rows if c['answerable'] is True]
        suites[suite]={'cases':len(rows),'evaluable_pipelines':sum(c['answerable'] is not None for c in rows),
            'matrix_against_B_non_disputed':matrix,'gold_disputed':disputed,'non_evaluable':nonevaluable,
            'false_accepts':false_accepts,'false_rejects':false_rejects,
            'accepted_answers':len(accepted),'abstentions':sum(c['answerable'] is False for c in rows),
            'contract_failures':[c['id'] for c in rows if any(s and s['status']=='validation_error' for s in c['stages'].values())],
            'B_true_contract_failures':[c['id'] for c in rows if not c.get('gold_disputed') and
                (c.get('historical_B') if suite=='historical27' else adjudication[c['id']]['B']) and
                any(s and s['status']=='validation_error' for s in c['stages'].values())],
            'structured_output_errors':[c['id'] for c in rows if any(s and s['status']=='structured_output_error' for s in c['stages'].values())],
            'API_errors':[{'id':a['id'],'stage':a['stage'],'error':a['error']} for a in selected_attempts if a['status']=='api_error'],
            'calls':len(selected_attempts),'retries':sum(max(0,s['attempt_count']-1) for c in rows for s in c['stages'].values() if s),
            'tokens':tokens,'latency':{s:distribution([r['stage_seconds'] for r in ss]) for s,ss in stages.items()} |
                {'end_to_end':distribution([c['end_to_end_seconds'] for c in rows])},
            'visible_claims':sum(len(c['public_output']['claims']) for c in accepted),
            'citation_occurrences':sum(len(cl['citations']) for c in accepted for cl in c['public_output']['claims'])}
        m=suites[suite];m['acceptance_precision']=matrix['TA']/(matrix['TA']+matrix['FA']) if matrix['TA']+matrix['FA'] else None
        m['acceptance_recall_evaluable']=matrix['TA']/(matrix['TA']+matrix['FR']) if matrix['TA']+matrix['FR'] else None
        m['coverage_all_cases']=len(accepted)/len(rows)
    return suites
