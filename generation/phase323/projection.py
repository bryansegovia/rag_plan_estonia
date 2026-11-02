"""Pure compatibility mapping; no interpretation or semantic classification."""
from copy import deepcopy


def project(requirements):
    value = deepcopy(requirements)
    value['schema_version'] = 'phase32.requirements.v1'
    for row in value['requirements']:
        row['data_type'] = None
        row['domain'] = None
        row['relation'] = None
    return value
