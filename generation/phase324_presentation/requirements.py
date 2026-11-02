"""Drop unanchored optional restrictions; preserve original semantic sources."""
import json
from generation.contracts import parse_wire
from generation.phase323.validator import requirements as validate
from generation.phase32.validator import failed

def requirements(raw,payload):
    try:
        value=parse_wire(raw);original=parse_wire(raw);changes=[]
        question=payload['question']
        for row in value['requirements']:
            for key in ['entity','unit','period']:
                attr=row[key]
                if type(attr) is str and attr.strip() and attr not in question:
                    row[key]=None;changes.append({'field':key,'original':attr,'requirement_id':row['requirement_id']})
            if type(row['conditions']) is list and all(type(s) is str and s.strip() for s in row['conditions']):
                retained=[]
                for attr in row['conditions']:
                    if attr in question:retained.append(attr)
                    else:changes.append({'field':'conditions','original':attr,'requirement_id':row['requirement_id']})
                row['conditions']=retained or None
        result=validate(json.dumps(value),payload)
        result['model_original_output']=original;result['normalizations']=changes
        return result
    except (ValueError,KeyError,TypeError) as exc:return failed([str(exc)])
