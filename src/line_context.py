from __future__ import annotations

import re

from src.models import LineContext

_FENCE_RE = re.compile(r"^\s*```")
_COMMENT_OPEN_RE = re.compile(r"<!--")
_COMMENT_CLOSE_RE = re.compile(r"-->")
_FULL_INLINE_COMMENT_RE = re.compile(r"<!--.*?-->")
_BLOCKQUOTE_RE = re.compile(r"^\s*>")


def classify_lines(text: str) -> list[LineContext]:
    """Return one LineContext per line of `text`, tracking multi-line state
    for fenced code blocks and HTML comments. Code-fence takes priority over
    everything else; an open HTML comment takes priority over blockquote.
    """
    lines = text.splitlines()
    contexts: list[LineContext] = []

    in_fence = False
    in_comment = False

    for line in lines:
        if in_fence:
            contexts.append(LineContext.CODE_FENCE)
            if _FENCE_RE.match(line):
                in_fence = False
            continue

        if _FENCE_RE.match(line):
            contexts.append(LineContext.CODE_FENCE)
            in_fence = True
            continue

        if in_comment:
            contexts.append(LineContext.COMMENT)
            if _COMMENT_CLOSE_RE.search(line):
                in_comment = False
            continue

        if _FULL_INLINE_COMMENT_RE.search(line):
            contexts.append(LineContext.COMMENT)
            continue

        if _COMMENT_OPEN_RE.search(line):
            contexts.append(LineContext.COMMENT)
            in_comment = True
            continue

        if _BLOCKQUOTE_RE.match(line):
            contexts.append(LineContext.BLOCKQUOTE)
            continue

        contexts.append(LineContext.PLAIN)

    return contexts
