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
            if re.search(r'\d', claim['text']) or bindings:
                if not bindings:
                    raise ValueError('numeric_claim_without_literal_bindings')
                pieces = []
                bundle_parts = list(quotes.values())
                for ref in refs:
                    loc = resolve(ref,payload,catalog)
                    header = loc.get('table_context',{}).get('header')
                    if header: bundle_parts.append(header['text'])
                bundle_text = '\n'.join(bundle_parts)
                for binding in bindings:
                    if type(binding) is not dict or set(binding) != {'source_evidence_id','source_text','value','measure','period','referent','unit'}:
                        raise ValueError('invalid_binding_fields')
                    source = quotes.get(binding['source_evidence_id'])
                    text = binding['source_text']
                    if type(text) is not str or not text.strip() or source is None or text not in source:
                        raise ValueError('binding_source_not_literal_in_claim_bundle')
                    if type(binding['value']) is not str or not binding['value'].strip() or binding['value'] not in text:
                        raise ValueError('binding_value_not_literal')
                    for key in ['measure','period','referent','unit']:
                        part = binding[key]
                        if part is not None and (type(part) is not str or not part.strip() or part not in bundle_text):
                            raise ValueError('binding_attribute_not_literal')
                    # Do not accept a value-only locator as a numerical answer.
                    if not re.search(r'[^\W\d_]',text,re.UNICODE):
                        raise ValueError('numeric_measure_not_identified')
                    if text not in pieces: pieces.append(text)
                if claim['text'] != '\n'.join(pieces):
                    raise ValueError('numeric_claim_rewrites_source_association')
            elif bindings:
                raise ValueError('bindings_without_numeric_claim')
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
