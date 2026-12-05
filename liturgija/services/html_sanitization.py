"""Server-side HTML allowlists for parish bulletin content."""
from __future__ import annotations

import copy

import nh3


LISTIC_FRAGMENT_TAGS = {
    'a', 'b', 'br', 'div', 'em', 'h3', 'h4', 'i', 'li', 'ol', 'p', 'span',
    'strong', 'u', 'ul',
}
LISTIC_DOCUMENT_TAGS = LISTIC_FRAGMENT_TAGS | {
    'article', 'footer', 'h1', 'h2', 'header', 'section', 'small', 'table',
    'tbody', 'td', 'th', 'thead', 'tr',
}
LISTIC_FRAGMENT_ATTRIBUTES = {'a': {'href', 'title'}}
LISTIC_DOCUMENT_ATTRIBUTES = {
    '*': {'class'},
    'a': {'href', 'title'},
}
LISTIC_URL_SCHEMES = {'http', 'https', 'mailto'}
LISTIC_CLEAN_CONTENT_TAGS = {
    'embed', 'iframe', 'math', 'object', 'script', 'style', 'svg', 'template',
}


def _clean(html: str, *, document: bool) -> str:
    return nh3.clean(
        str(html or ''),
        tags=LISTIC_DOCUMENT_TAGS if document else LISTIC_FRAGMENT_TAGS,
        clean_content_tags=LISTIC_CLEAN_CONTENT_TAGS,
        attributes=(
            LISTIC_DOCUMENT_ATTRIBUTES
            if document
            else LISTIC_FRAGMENT_ATTRIBUTES
        ),
        url_schemes=LISTIC_URL_SCHEMES,
        link_rel='noopener noreferrer',
        strip_comments=True,
    ).strip()


def sanitize_listic_fragment_html(html: str | None) -> str:
    """Clean HTML originating from a bulletin rich-text field."""
    return _clean(str(html or ''), document=False)


def sanitize_listic_document_html(html: str | None) -> str:
    """Clean generated or legacy bulletin HTML before it reaches `safe`."""
    return _clean(str(html or ''), document=True)


def sanitize_listic_layout(layout: dict | None) -> dict:
    """Return a copy whose user-editable block bodies are sanitized."""
    sanitized = copy.deepcopy(layout) if isinstance(layout, dict) else {}
    blocks = sanitized.get('blocks')
    if not isinstance(blocks, list):
        sanitized['blocks'] = []
        return sanitized
    for block in blocks:
        if isinstance(block, dict):
            block['body'] = sanitize_listic_fragment_html(block.get('body'))
    return sanitized
