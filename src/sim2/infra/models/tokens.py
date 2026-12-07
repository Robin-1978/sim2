"""Conservative language-aware budget estimation."""

_CJK_RANGES = (
    (0x3040, 0x30FF),  # Hiragana / Katakana
    (0x3400, 0x4DBF),  # CJK Extension A
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0xAC00, 0xD7AF),  # Hangul
)


def estimate_tokens(text: str) -> int:
    """Cheap language-aware token estimate used when no tokenizer is configured.

    ASCII prose is roughly four characters per token.  CJK text is closer to
    one token per character.  This is deliberately conservative enough for a
    budget guard; provider-reported usage remains the source of truth.
    """

    cjk = 0
    other = 0
    for char in str(text or ""):
        codepoint = ord(char)
        if any(start <= codepoint <= end for start, end in _CJK_RANGES):
            cjk += 1
        else:
            other += 1
    return int(cjk + other / 4 + 0.999)
