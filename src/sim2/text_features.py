"""Deterministic lexical features for ranking short, multilingual game text."""

import re


_STOPWORDS = {
    "a", "an", "and", "are", "at", "be", "before", "by", "for", "from", "in", "is", "it", "of", "on", "one", "or", "the", "to", "was", "were", "with", "you",
}


def lexical_tokens(text: str) -> set[str]:
    """Return small multilingual lexical units for the no-model fallback."""

    lowered = text.casefold()
    tokens = {token for token in re.findall(r"[a-z0-9]+", lowered) if len(token) > 1 and token not in _STOPWORDS}
    # A character fallback keeps Chinese/Japanese/Korean memory usable when
    # the optional embedding model is not installed.  Bigrams reduce matches
    # on isolated common characters while remaining deterministic.
    cjk = "".join(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", lowered))
    tokens.update(cjk[index:index + 2] for index in range(max(0, len(cjk) - 1)))
    return tokens
