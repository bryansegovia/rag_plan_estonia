"""Uniform, source-exact normalization; no semantics, fuzzy matching or gold."""
import json
from generation.phase32.validator import failed
from generation.phase323.evidence_catalog import resolve
from generation.phase324_rerun.validator import grounding as validate_original

def grounding(raw, requirements, payload, catalog):
    try:
        value=json.loads(raw)
        changes=[]
        for claim in value['claims']:
            quotes={ref['evidence_id']:resolve(ref,payload,catalog)['quote'] for ref in claim['evidence']}
            parts=list(quotes.values())
            for ref in claim['evidence']:
                header=resolve(ref,payload,catalog).get('table_context',{}).get('header')
                if header:parts.append(header['text'])
            bundle='\n'.join(parts)
            for binding in claim['numeric_bindings']:
                for key in ['measure','period','referent','unit']:
                    attr=binding[key]
                    if attr is not None:
                        if type(attr) is not str or not attr.strip():
                            return failed(['invalid_binding_attribute_type'])
                        if attr not in bundle:
                            changes.append({'kind':'unverified_optional_annotation_removed','claim_id':claim['claim_id'],'field':key,'original':attr})
                            binding[key]=None
                quote=quotes.get(binding['source_evidence_id'])
                # Permit an entire literal sentence, never a paraphrase or reassignment.
                if (quote and claim['text'] in quote and binding['source_text'] in claim['text']
                        and binding['value'] in claim['text'] and binding['source_text']!=claim['text']):
                    changes.append({'kind':'literal_source_span_expanded_to_literal_claim','claim_id':claim['claim_id'],'source_evidence_id':binding['source_evidence_id']})
                    binding['source_text']=claim['text']
        result=validate_original(json.dumps(value),requirements,payload,catalog)
        result['presentation_normalizations']=changes
        result['model_original_output']=json.loads(raw)
        return result
    except (ValueError,TypeError,KeyError) as exc:
        return failed([str(exc)])
