def is_listed(name: str | None, names: tuple[str | None, ...], /) -> bool:
    listed = [each.lower() for each in names if each is not None]
    return name is not None and name.lower() in listed
