"""Unchanged claims-only answer, with separate provenance-only citation context."""
from generation.phase32.renderer import render as historical_render
from .citation_context import context


def render(validation, payload, catalog):
    output = historical_render(validation, payload, catalog)
    if output and output['answerable']:
        for claim in output['claims']:
            for citation in claim['citations']:
                citation['citation_context'] = context(citation)
    return output
