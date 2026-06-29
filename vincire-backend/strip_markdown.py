"""
strip_markdown.py — Remove markdown bold markers (**text**) from report text.
No AI involved. Pure regex/string operations.
"""

import re

_BOLD_RE = re.compile(r'\*\*(.+?)\*\*', re.DOTALL)
_ITALIC_STAR_RE = re.compile(r'\*(.+?)\*', re.DOTALL)


def strip_bold(text: str) -> str:
    """
    Remove **bold** markers, leaving the inner text intact.
    Also strips lone * italic markers.
    Does NOT touch headers (#), links, code blocks, etc.
    """
    if not text:
        return text
    result = _BOLD_RE.sub(r'\1', text)
    result = _ITALIC_STAR_RE.sub(r'\1', result)
    return result


def strip_bold_from_dict(data: dict) -> dict:
    """
    Recursively strip bold markers from all string values in a dict.
    """
    out = {}
    for k, v in data.items():
        if isinstance(v, str):
            out[k] = strip_bold(v)
        elif isinstance(v, dict):
            out[k] = strip_bold_from_dict(v)
        elif isinstance(v, list):
            out[k] = [strip_bold(i) if isinstance(i, str) else i for i in v]
        else:
            out[k] = v
    return out
