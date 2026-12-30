from ritmelli.sources.effects import Resolved


def another_song(ref: str, found: Resolved, /) -> bool:
    """A site can put another song under the link of a record, and only its id tells."""
    record = ref.removeprefix("shelf:")
    by_link = record != ref and "://" in found.of.ref
    return by_link and found.id not in (None, record)
