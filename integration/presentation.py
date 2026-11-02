"""Extractive presentation of validated claims; never rewrites facts or numbers."""
import re
import unicodedata


def key(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def sentences(text):
    # Decimal points and abbreviations followed by lowercase are preserved.
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÜÑ¿¡])', text.strip()) if s.strip()]


def overlaps(a, b):
    def terms(text):
        plain = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c))
        return {t for t in re.findall(r'\w+', plain) if len(t) > 3}
    left, right = terms(a), terms(b)
    # Only suppress near-duplicates in the short view. Distinct figures remain
    # visible, and every original proposal remains in the expanded evidence.
    return (min(len(left), len(right)) >= 8 and
            re.findall(r'\d+(?:[.,]\d+)*', a) == re.findall(r'\d+(?:[.,]\d+)*', b) and
            len(left & right) / min(len(left), len(right)) >= .75)


def present(claims, chunks, overview):
    seen, paragraphs, candidates = set(), [], []
    by_id = {c['chunk_id']: c for c in chunks or []}
    for claim in claims:
        fresh = []
        for line in claim['text'].splitlines():
            for sentence in sentences(line):
                normalized = key(sentence)
                if normalized in {'¿como intervenimos?', '¿cómo intervenimos?', 'compromisos concretos:', '¿qué proponemos?'}:
                    continue
                if normalized not in seen:
                    seen.add(normalized)
                    fresh.append(sentence)
        if not fresh:
            continue
        paragraphs.append(' '.join(fresh))
        sources = [by_id.get(c['chunk_id'], {}) for c in claim.get('citations', [])]
        group = next((s.get('program') or s.get('subsection') for s in sources
                      if s.get('program') or s.get('subsection')), 'general')
        candidates.extend((str(group), [sentence], claim) for sentence in fresh)
    full = '\n\n'.join(paragraphs)
    if not overview:
        return {'answer': full}
    # One representative per program first, then remaining proposals. Preserve
    # complete sentences and trace each displayed excerpt to its validated claim.
    groups, first, rest = set(), [], []
    # Concrete interventions precede generic objectives/background. This only
    # changes presentation order; full validated evidence remains available.
    def background(candidate):
        text = key(candidate[1][0]).lstrip('⚫•- ')
        return text.startswith(('fortalecimiento de ', 'fortalecer los ', 'impulsar el ',
                                'mejorar la ', 'garantizar el ', 'promover la '))
    concrete = [candidate for candidate in candidates if not background(candidate)]
    for candidate in concrete or candidates:
        group = candidate[0]
        if group in groups:
            rest.append(candidate)
        else:
            groups.add(group)
            first.append(candidate)
    points, used, words = [], set(), 0
    for _, options, claim in first + rest:
        sentence = next((s for s in options if key(s) not in used and
                         3 <= len(s.split()) <= 65 and not s.endswith(('?', ':')) and
                         (s.endswith(('.', '!')) or len(s.split()) >= 12)), None)
        if not sentence:
            continue
        if any(overlaps(sentence, point['text']) for point in points):
            continue
        size = len(sentence.split())
        if points and words + size > 300:
            continue
        used.add(key(sentence))
        points.append({'text': sentence, 'claim_id': claim['claim_id']})
        words += size
        if len(points) == 8:
            break
    if not points:
        return {'answer': full}
    return {'answer': '\n\n'.join(p['text'] for p in points),
            'summary_points': points, 'expanded_answer': full,
            'presentation': 'extractive_overview'}
