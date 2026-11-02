"""Precise literal locators for semicolon-separated territorial commitment lists."""
import hashlib
import re


def refine(catalog):
    units = []
    for unit in catalog['units']:
        text = unit['text']
        if not text.startswith('Compromisos concretos:') or ';' not in text or unit['table_context']['status'] != 'not_applicable':
            units.append(unit)
            continue
        # Only explicit lists: do not split arbitrary prose, tables, conditions
        # or figures. Each item retains its complete original wording.
        for match in re.finditer(r'[^;]+', text):
            part = match.group()
            left = len(part) - len(part.lstrip())
            start = unit['start'] + match.start() + left
            end = unit['start'] + match.end() - (len(part) - len(part.rstrip()))
            quote = part.strip()
            if quote.startswith('Compromisos concretos:'):
                prefix = len('Compromisos concretos:')
                extra = len(quote[prefix:]) - len(quote[prefix:].lstrip())
                start += prefix + extra
                quote = quote[prefix:].lstrip()
            identity = f"{unit['chunk_id']}:{unit['chunk_sha256']}:{start}:{end}"
            units.append({**unit, 'start': start, 'end': end, 'text': quote,
                          'evidence_id': 'e-' + hashlib.sha256(identity.encode()).hexdigest()[:20]})
    return {**catalog, 'units': units}
