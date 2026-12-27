def is_listed(name: str | None, names: tuple[str, ...], /) -> bool:
    return name is not None and name.lower() in [each.lower() for each in names]
