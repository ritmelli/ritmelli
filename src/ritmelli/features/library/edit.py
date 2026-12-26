"""Rename a record of the shelf, give it a short title for the phone or an icon for the
quick sounds, or put it in the quick sounds by hand or take it out. The deck shows the
new title at once when it plays that record. A record that left the shelf refuses.
While the shelf file did not open, the shelf is read only, and an edit refuses. The
title and the quick sounds are as the PATCH /api/library/{iid} in
`server.py:2078-2088` of `v0.7.0`, which had no short title and no icon, and left the
album title of a renamed record as it was."""

from dataclasses import dataclass, replace

from ritmelli.features.library.ops.icon import icon
from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.ops.short_title import short_title
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.renamed import renamed
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.storage.effects import SaveShelf


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Edit(Command):
    """id is the record.
    title is its new name, and takes the place of its album title too, when it has one:
    the screen shows the album title first. A blank one keeps the name it has.
    quick puts the record in the quick sounds, or takes it out. A record up to 15 s is
    there anyway.
    icon is the name of the icon the record shows as a quick sound: None keeps it, an
    empty one goes back to the default icon, and a name that ops/icon.py accepts takes
    its place. Another one refuses with library.bad_icon.
    short_title is the name for the pill of a quick sound on the phone: None keeps it,
    a blank one clears it, and another replaces it with no spaces at its ends."""

    id: str
    title: str | None = None
    quick: bool | None = None
    icon: str | None = None
    short_title: str | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        if read_only(state):
            return Outcome(state, rejected=Rejected("library.read_only"))
        library = state[LibraryState]
        record = next((each for each in library.shelf if each.id == self.id), None)
        if record is None:
            return Outcome(state, rejected=Rejected("library.missing"))
        picked = icon(self.icon, record.icon)
        if isinstance(picked, Rejected):
            return Outcome(state, rejected=picked)
        given = self.title or ""
        named = bool(given.strip())
        title = given if named else record.title
        album_title = title if named and record.album_title else record.album_title
        quick = record.quick if self.quick is None else self.quick
        edited = replace(
            record,
            title=title,
            album_title=album_title,
            quick=quick,
            short_title=short_title(self.short_title, record.short_title),
            icon=picked,
        )
        shelf = tuple(edited if each.id == self.id else each for each in library.shelf)
        saved = state.put(replace(library, shelf=shelf))
        deck = renamed(saved, f"shelf:{self.id}", title)
        return Outcome(deck, effects=(SaveShelf(shelf),))
