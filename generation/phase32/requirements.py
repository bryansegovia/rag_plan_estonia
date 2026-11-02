"""Question locators only: no semantic segmentation or classification."""
def segments(question):
    result = []
    offset = 0
    for line in question.splitlines(keepends=True):
        value = line.strip()
        if value:
            start = offset + len(line) - len(line.lstrip())
            result.append({'segment_id': f'q{len(result)+1}', 'start': start,
                           'end': start+len(value), 'text': value})
        offset += len(line)
    return result


def payload(question):
    return {'schema_version': 'phase32.question.v1', 'question': question,
            'question_segments': segments(question)}
