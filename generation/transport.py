"""Frozen availability-only retry policy; never evaluates answer quality."""
import re


def retry_delay(error, attempt, config):
    code = error.get('code')
    if code not in (429, 503) or attempt >= config['max_attempts_per_case']:
        return None
    message = error.get('message', '')
    if code == 429 and any(word in message.lower() for word in ('perday', 'per_day', 'requestsperday', 'daily', 'quotaValue\': \'0')):
        return None
    schedule = config['backoff_429_seconds'] if code == 429 else config['backoff_503_seconds']
    delay = schedule[attempt - 1]
    # SDK error strings retain RetryInfo and server retry guidance, if supplied.
    match = re.search(r'(?:retry in |retryDelay[\"\x27: ]+)([\d.]+)s', message, re.I)
    if match:
        delay = max(delay, float(match[1]))
    return delay if delay <= config['maximum_retry_wait_seconds'] else None
