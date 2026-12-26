from collections.abc import Mapping
from dataclasses import replace

from ritmelli.features.library.ops.to_confirm import to_confirm
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ChannelFound
from ritmelli.storage.effects import SaveShelf


def _name(channel: str | None, /) -> str:
    return (channel or "").lower().rstrip().removesuffix(" - topic").strip()


@on(ChannelFound)
def channel_found(state: State, event: ChannelFound, /) -> Outcome[Result]:
    library, asked, name = state[LibraryState], event.of.ref, _name(event.channel)
    confirmed = {
        f"shelf:{each.id}"
        for each in library.shelf
        if name and to_confirm(each) == asked and _name(each.channel) == name
    }
    if not confirmed:
        return Outcome(state)
    shelf = tuple(
        replace(each, from_youtube=True) if f"shelf:{each.id}" in confirmed else each
        for each in library.shelf
    )
    sure = {"from_youtube": True, "video": asked.removeprefix("youtube:")}

    def changes(each: Entry | Track) -> Mapping[str, object]:
        same = each.ref in confirmed and _name(each.channel) == name
        return sure if same else {}

    kept = change_copies(state.put(replace(library, shelf=shelf)), changes)
    return Outcome(kept, effects=(SaveShelf(shelf),))
