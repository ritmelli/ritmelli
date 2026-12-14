def short_title(given: str | None, kept: str | None, /) -> str | None:
    if given is None:
        return kept
    return given.strip() or None
