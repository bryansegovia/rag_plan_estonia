"""Read-only SHA-256 checks of every protected historical file."""
import hashlib
import json
from retrieval.core import ROOT, write_json


def check(output_name='historical_integrity_before_generation.json'):
    base = ROOT/'data/phase322'
    before = json.loads((base/'protected_before.json').read_text(encoding='utf8'))
    changed = [name for name, digest in before.items()
               if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != digest]
    result = dict(protected_count=len(before), changed_or_missing=changed, all_unchanged=not changed)
    write_json(base/output_name,result)
    print(result)
    if changed:
        raise SystemExit(1)
    return result


if __name__ == '__main__': check()
