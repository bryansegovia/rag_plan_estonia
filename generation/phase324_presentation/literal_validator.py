"""Structural checks and literal numerical presentation, never an NLP classifier.

Numerical claims are an ordered concatenation of source substrings from their
own existing locators. This prevents free rewriting of value/period associations.
Semantic entailment of nonnumerical prose still requires offline review.
"""
import re
import json
from generation.phase323.validator import requirements
from generation.phase32.validator import load, strings, failed, grounding as legacy_grounding
from generation.phase323.evidence_catalog import resolve
from generation.phase32.contracts import FACETS


def grounding(raw, frozen_requirements, payload, catalog):
    try:
        value = load(raw, ['schema_version', 'answerable', 'requirements', 'claims'],
                     'phase324.grounding.v1')
        if type(value['answerable']) is not bool or type(value['requirements']) is not list or type(value['claims']) is not list:
            raise ValueError('invalid_decision_arrays')
        original_value = json.loads(json.dumps(value))
        normalizations = []
        # Objective, fail-closed consistency. Never infer support from text.
        for row in value['requirements']:
            if type(row) is not dict: raise ValueError('invalid_support_fields')
            expected_status='contradicted' if row.get('proposition_polarity')=='refuted' else 'supported'
            if row.get('epistemic_sufficient') is True and row.get('status')!=expected_status:
                row['epistemic_sufficient']=False
                row['status']='ambiguous'
                row['missing_facets']=['relation']
            if (row.get('epistemic_sufficient') is False or row.get('requested_value_supported') is False
                    or row.get('absence_reason') is not None):
                row['epistemic_sufficient'] = False
                row['status'] = 'insufficient' if row.get('status') not in ['insufficient','ambiguous'] else row['status']
                if not row.get('missing_facets'): row['missing_facets'] = ['data_type']
        if any(row.get('epistemic_sufficient') is False for row in value['requirements']):
            value['answerable'] = False
            value['claims'] = []
            for row in value['requirements']: row['claim_ids'] = []
        if value != original_value:
            normalizations.append('fail_closed_abstention_no_partial_public_claims')
        decisions = {}
        for row in value['requirements']:
            keys = {'requirement_id','status','epistemic_sufficient','proposition_polarity',
                    'requested_value_supported','absence_reason','evidence','missing_facets','claim_ids'}
            if type(row) is not dict or set(row) != keys:
                raise ValueError('invalid_support_fields')
            rid = row['requirement_id']
            if type(rid) is not str or rid in decisions:
                raise ValueError('duplicate_requirement')
            if type(row['epistemic_sufficient']) is not bool:
                raise ValueError('invalid_epistemic_type')
            if row['requested_value_supported'] is not None and type(row['requested_value_supported']) is not bool:
                raise ValueError('invalid_requested_value_type')
            if row['absence_reason'] is not None and (type(row['absence_reason']) is not str or not row['absence_reason'].strip()):
                raise ValueError('invalid_absence_reason')
            if row['proposition_polarity'] not in ['confirmed','refuted','not_applicable','unknown']:
                raise ValueError('invalid_polarity')
            sufficient = row['epistemic_sufficient']
            expected = 'contradicted' if row['proposition_polarity']=='refuted' else 'supported'
            if sufficient:
                if row['status'] != expected or row['proposition_polarity']=='unknown' or row['absence_reason'] is not None or row['requested_value_supported'] is False:
                    raise ValueError('sufficiency_polarity_or_absence_mismatch')
            elif row['status'] not in ['insufficient','ambiguous']:
                raise ValueError('insufficient_status_mismatch')
            decisions[rid] = row
        # Reuse frozen ID/quote/coverage checks through a compatibility view.
        # A refuted yet answerable proposition projects to epistemic support.
        compatible = {'schema_version':'phase32.grounding.v1',
                      'answerable':value['answerable'], 'requirements':[], 'claims':[]}
        for row in value['requirements']:
            compatible['requirements'].append({k:row[k] for k in
                ['requirement_id','evidence','missing_facets','claim_ids']} | {
                'status':'supported' if row['epistemic_sufficient'] else row['status']})
        for claim in value['claims']:
            if type(claim) is not dict or set(claim) != {'claim_id','requirement_ids','text','evidence','evidence_bundle_complete','numeric_bindings'}:
                raise ValueError('invalid_claim_fields')
            if claim['evidence_bundle_complete'] is not True:
                raise ValueError('incomplete_claim_evidence_bundle')
            refs = claim['evidence']
            if type(refs) is not list:
                raise ValueError('invalid_evidence_array')
            quotes = {ref['evidence_id']:resolve(ref,payload,catalog)['quote'] for ref in refs}
            bindings = claim['numeric_bindings']
            if type(bindings) is not list or type(claim['text']) is not str:
                raise ValueError('invalid_numeric_bindings')
            if re.search(r'\d',claim['text']) or bindings:
                # Visible numeric prose is reconstructed only from exact source spans.
                pieces=[]
                if bindings:
                    bundle_parts=list(quotes.values())
                    for ref in refs:
                        header=resolve(ref,payload,catalog).get('table_context',{}).get('header')
                        if header:bundle_parts.append(header['text'])
                    bundle='\n'.join(bundle_parts)
                    for binding in bindings:
                        keys={'source_evidence_id','source_text','value','measure','period','referent','unit'}
                        if type(binding) is not dict or set(binding)!=keys: raise ValueError('invalid_binding_fields')
                        source=quotes.get(binding['source_evidence_id']);text=binding['source_text']
                        if type(text) is not str or not text.strip() or source is None or text not in source:
                            raise ValueError('binding_source_not_literal_in_claim_bundle')
                        if type(binding['value']) is not str or not binding['value'].strip() or binding['value'] not in text:
                            raise ValueError('binding_value_not_literal')
                        if not re.search(r'[^\W\d_]',text,re.UNICODE):raise ValueError('value_only_span')
                        for key in ['measure','period','referent','unit']:
                            attr=binding[key]
                            if attr is not None:
                                if type(attr) is not str or not attr.strip():raise ValueError('invalid_binding_attribute_type')
                                if attr not in bundle:
                                    binding[key]=None
                                    normalizations.append('unverified_optional_annotation_removed:'+key)
                        if text not in pieces:pieces.append(text)
                    literal_text='\n'.join(pieces)
                    # Keep a longer literal claim if every line already occurs in a cited locator.
                    lines=claim['text'].split('\n')
                    if lines and all(line.strip() and any(line in q for q in quotes.values()) for line in lines):
                        literal_text=claim['text']
                else:
                    lines=claim['text'].split('\n')
                    if not lines or not all(line.strip() and re.search(r'[^\W\d_]',line,re.UNICODE) and any(line in q for q in quotes.values()) for line in lines):
                        raise ValueError('numeric_claim_without_literal_spans')
                    literal_text=claim['text']
                    normalizations.append('numeric_claim_verified_by_exact_line_offsets_no_inferred_attributes')
                if claim['text']!=literal_text:
                    claim['text']=literal_text
                    normalizations.append('numeric_visible_claim_constructed_from_exact_source_spans')
            compatible['claims'].append({k:claim[k] for k in ['claim_id','requirement_ids','text','evidence']})
        result = legacy_grounding(json.dumps(compatible),frozen_requirements,payload,catalog)
        if not result['valid']: return result
        result['output'] = value
        result['normalizations'] = normalizations
        result['model_original_output'] = original_value
        result['numeric_presentation_policy'] = 'literal_source_spans_only_no_semantic_classification'
        return result
    except (ValueError,KeyError,TypeError) as exc:
        return failed([str(exc)])
