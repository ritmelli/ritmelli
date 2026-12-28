from collections.abc import Iterator
from dataclasses import replace
from itertools import permutations

import ritmelli.features
from ritmelli.audio.effects import DeckStarted, LoadDeck, PositionRead, ReadPosition
from ritmelli.features.autoplay.on_album_track_failed import album_lookup_failed
from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import ALBUM
from ritmelli.features.autoplay.on_similar_asked import similar_asked
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_songs_test import OTHER, SEED
from ritmelli.features.autoplay.on_similar_found_test import ADDED, ASKED, similar
from ritmelli.features.autoplay.on_waited import waited
from ritmelli.features.autoplay.on_waited_failed_test import LOOKUP as RETRY
from ritmelli.features.autoplay.ops import order_by_tempo
from ritmelli.features.autoplay.ops.ask_tempo_test import CHOSEN
from ritmelli.features.autoplay.ops.left_out import known_songs
from ritmelli.features.autoplay.ops.next_hour import left_to_add, next_hour, places
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, RECORD, SAVED
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import (
    AutoplayState,
    SimilarAsked,
    VideoAlbumTrack,
)
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import SwapAsked, Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event, Outcome, Rejected, Result, State
from ritmelli.kernel.codec import decode
from ritmelli.kernel.command import discover
from ritmelli.sources import effects
from ritmelli.sources.effects import AlbumTrackFound, FindAlbumTrack, Similar
from ritmelli.storage.effects import AudioFound, FindAudio

REGISTRY = discover(ritmelli.features)
MIX = Similar(effects.Hit(CLIP, "One", 200.0, "Artist Official Channel", None), None)
SONG = replace(MIX, kind="song")
VIDEO = replace(MIX, kind="video")
LOOKUP = FindAlbumTrack(MIX.hit, None)
TRACK = effects.AlbumTrack(ALBUM, "One", "Artist", None, 200.0)
GUEST = replace(TRACK, ref="youtube:album000002", artist="Artist, Guest")
ANSWER = AlbumTrackFound(LOOKUP, TRACK)
THIRD = Similar(replace(MIX.hit, ref="youtube:third000001", channel="Artist"), "song")
UPLOAD = Similar(replace(THIRD.hit, channel="Artist - Topic"), None)
MATCH = replace(ANSWER, of=FindAlbumTrack(UPLOAD.hit, None))
DIRECT = replace(MATCH, track=replace(TRACK, ref=CLIP))
SAME = replace(MATCH, track=replace(TRACK, ref="youtube:album000003"))
SECOND = replace(RECORD, id="r2", youtube_id=UPLOAD.hit.ref[8:])
BOTH = State().put(LibraryState(shelf=(RECORD, SECOND)))
LOOKED = (VideoAlbumTrack(CLIP, TRACK),)
EMPTY = SAVED.put(QueueState())
CACHED = EMPTY.put(AutoplayState(looked_up=(VideoAlbumTrack(ALBUM, GUEST),)))


def radio(state: State, number: int, *rows: Similar) -> State:
    seed = Track(f"youtube:seed{number:07d}", "Next")
    found = effects.SimilarFound(replace(ASKED, ref=seed.ref), rows)
    return similar_found(follow(state, seed), found).state


def both_orders(
    state: State, a: AlbumTrackFound, b: AlbumTrackFound
) -> Iterator[State]:
    for first, last in permutations((a, b)):
        early = swap_for_album_track(state, first).state
        yield swap_for_album_track(early, last).state


def send(state: State, name: str, **args: str | int) -> Outcome[Result]:
    command = decode(REGISTRY.commands[name], args)
    assert not isinstance(command, Rejected)
    apply = getattr(command, "apply", None)
    assert apply is not None
    return apply(state)


def react(state: State, feature: str, event: Event) -> Outcome[Result]:
    return REGISTRY.reactions[feature, type(event)](state, event)


def play_next(state: State) -> State:
    skip = send(state, "skip")
    assert isinstance(skip.reply_on, effects.Resolve)
    load = react(skip.state, "queue", effects.Resolved(skip.reply_on, "memory:clip"))
    assert isinstance(load.reply_on, LoadDeck)
    start = react(load.state, "queue", DeckStarted(load.reply_on, 1, 0.0))
    asked = start.events[-1]
    assert isinstance(asked, SimilarAsked)
    return similar_asked(start.state, asked).state


def test_previous_keeps_the_recording_saved_during_playback() -> None:
    row = replace(MIX, hit=replace(MIX.hit, channel=TRACK.artist))
    pending = radio(State().put(SEED), 1, row, UPLOAD)
    answer = AlbumTrackFound(FindAlbumTrack(row.hit, None), TRACK)
    heard = play_next(swap_for_album_track(pending, MATCH).state)
    assert not swap_for_album_track(heard, answer).state[QueueState].items
    save = send(play_next(pending), "save", youtube_id=CLIP[8:])
    job = save.effects[-1]
    assert isinstance(job, effects.DownloadAudio)
    reply = effects.Downloaded(job, "clip.webm", row.hit, ADDED)
    done = react(save.state, "library", reply)
    asked = done.events[0]
    assert isinstance(asked, SwapAsked)
    find = react(done.state, "playback", asked).effects[0]
    assert isinstance(find, FindAudio)
    saved = react(done.state, "playback", AudioFound(find, "memory:file")).state
    read = send(saved, "previous").reply_on
    assert isinstance(read, ReadPosition)
    back = react(saved, "queue", PositionRead(read, 1.0)).state
    assert back[AutoplayState].looking_up == (CLIP, UPLOAD.hit.ref)
    restored, upload = back[QueueState].items
    assert restored.ref == "shelf:Clip0000001"
    library = back[LibraryState]
    saved_both = back.put(replace(library, shelf=(*library.shelf, SECOND)))
    moved = send(saved_both, "move", qid=upload.qid, to=0).state
    for state in (back, moved):
        for end in both_orders(state, answer, MATCH):
            assert end[QueueState].items == state[QueueState].items[:1]
    gone = send(back, "remove", qid=upload.qid).state
    excluded = swap_for_album_track(gone, replace(MATCH, track=GUEST)).state
    same = replace(answer, track=replace(GUEST, ref=ALBUM))
    assert not swap_for_album_track(excluded, same).state[QueueState].items


def test_a_saved_clip_uses_its_video_for_lookup_and_queue_order() -> None:
    rows = (Similar(replace(MIX.hit, ref=CASED.ref), "upload"), VIDEO)
    listed = SAVED.put(AutoplayState(found=rows, refused=(CASED.ref,)))
    asked = similar_found(listed, effects.SimilarFound(ASKED, (MIX,)))
    assert asked.state[AutoplayState].found == (VIDEO,)
    assert asked.effects == (FindAlbumTrack(MIX.hit, "video"),)
    queue = (HEAD, CASED)
    ordered = SAVED.put(QueueState(queue)).put(AutoplayState(found=rows))
    assert next_hour(ordered, queue, len(queue)) == [CASED, HEAD]
    assert unanswered(ordered) == {HEAD.ref, CASED.ref}
    answered = AutoplayState(found=rows, looked_up=LOOKED)
    assert unanswered(ordered.put(answered)) == {CASED.ref}
    album, other = swap(ordered, CLIP, TRACK)[QueueState].items
    assert (album.ref, album.video, other) == (ALBUM, None, CASED)
    chosen = replace(HEAD, qid="q2", similar=False)
    mixed = SAVED.put(QueueState((album, chosen)))
    assert known_songs(mixed) == {ALBUM}
    assert radio(mixed, 2, SONG)[QueueState].items == (chosen,)
    for found in ((), (SONG,), (MIX,)):
        back = SAVED.put(AutoplayState(found=found))
        assert not unanswered(back) and swap(back, CLIP, TRACK) == back
    album = Similar(replace(MIX.hit, ref=ALBUM), "song")
    for row in (MIX, SONG):
        listed = AutoplayState(found=(row, album), looked_up=LOOKED)
        start = State().put(listed)
        assert places(start) == {CLIP: 0, ALBUM: 0}
        assert not left_to_add(start.put(QueueState(played=(ALBUM,))))
        assert [e.ref for e in left_to_add(start)] == [ALBUM if row is MIX else CLIP]
        assert [e.ref for e in left_to_add(EMPTY.put(listed))] == [CLIP]
    video = AutoplayState(found=(VIDEO,))
    assert unanswered(State().put(video)) == {CLIP}
    assert not unanswered(State().put(replace(video, looked_up=LOOKED)))
    loop = (*LOOKED, VideoAlbumTrack(ALBUM, DIRECT.track))
    assert not unanswered(State().put(replace(video, looked_up=loop)))


def test_a_song_confirmed_by_the_next_radio_needs_no_swap_or_retry() -> None:
    for base in (State(), EMPTY):
        pending = radio(base, 1, MIX)
        new = similar_found(pending, effects.SimilarFound(ASKED, (OTHER, SONG))).state
        assert new[AutoplayState].found == (SONG, OTHER)
        moved = send(new, "move", qid=new[QueueState].items[0].qid, to=1).state
        for q in (new, radio(moved, 2, OTHER)):
            late = swap_for_album_track(q, ANSWER).state
            assert late[QueueState] == q[QueueState]
            failed = album_lookup_failed(q, effects.AlbumTrackFailed(LOOKUP, "error"))
            assert LOOKUP not in waited(failed.state, RETRY).effects
            again = similar_found(late, effects.SimilarFound(ASKED, (MIX, THIRD))).state
            assert again[QueueState] == late[QueueState]


def test_a_saved_mix_entry_keeps_its_recording_and_leaves_out_its_album_track() -> None:
    listed = similar_found(EMPTY, effects.SimilarFound(ASKED, (MIX, UPLOAD)))
    assert listed.effects == (LOOKUP, MATCH.of)
    upload = listed.state[QueueState].items[1]
    ordinary = send(listed.state, "move", qid=upload.qid, to=0).state
    for end in both_orders(ordinary, ANSWER, MATCH):
        (only,) = end[QueueState].items
        assert only.qid == upload.qid and only.pinned and only.ref == ALBUM
    both = radio(BOTH, 1, MIX, UPLOAD)
    pinned = send(both, "move", qid=both[QueueState].items[0].qid, to=1).state
    for state in (listed.state, pinned, radio(pinned, 2, UPLOAD)):
        entry = next(e for e in state[QueueState].items if e.ref == CLIP)
        direct = replace(ANSWER, track=DIRECT.track)
        pairs = [(ANSWER, MATCH), (direct, DIRECT)]
        if entry.pinned:
            pairs.append((ANSWER, SAME))
            duo = replace(MATCH, track=replace(TRACK, artist="Artist, Duo"))
            pairs.append((ANSWER, duo))
        for pair in pairs:
            for end in both_orders(state, *pair):
                assert end[QueueState].items == (entry,)
    kept = swap_for_album_track(radio(EMPTY, 1, MIX), ANSWER).state
    offers = radio(EMPTY, 1, MIX, THIRD)
    moved = send(offers, "move", qid=offers[QueueState].items[0].qid, to=1).state
    moved = swap_for_album_track(moved, ANSWER).state
    assert [e.ref for e in moved[QueueState].items] == [CLIP]
    pending = radio(moved, 2, UPLOAD)
    guest = swap_for_album_track(pending, replace(MATCH, track=GUEST)).state
    pin, other = guest[QueueState].items
    assert (pin.ref, other.ref) == (CLIP, GUEST.ref)
    assert other.qid == pending[QueueState].items[1].qid
    live = swap_for_album_track(pending, SAME).state
    for q in (live, radio(live, 3, UPLOAD)):
        assert [e.ref for e in q[QueueState].items] == [CLIP]
    assert follow(moved, Track(ALBUM, "One"))[QueueState].items == ()
    both = radio(moved, 2, THIRD, OTHER)
    pin, clean = both[QueueState].items
    assert (pin.ref, clean.ref) == (CLIP, OTHER.hit.ref)
    assert not left_to_add(refuse_with_songs(both.put(QueueState((clean,))), (pin,)))
    copy = Similar(replace(MIX.hit, ref="youtube:copy0000001"), None)
    once = radio(kept, 2, MIX, replace(THIRD, kind=None), copy)
    assert [each.ref for each in once[QueueState].items] == [CLIP]
    assert left_to_add(once) == []
    offered = radio(kept, 2, THIRD)
    refused = refuse_with_songs(offered.put(QueueState()), offered[QueueState].items)
    assert radio(refused, 3, MIX, OTHER)[QueueState].items[0].ref == OTHER.hit.ref


def test_a_saved_mix_entry_also_matches_the_album_lookup_of_its_album_track() -> None:
    chosen = replace(CHOSEN, ref=GUEST.ref)
    queued = radio(CACHED.put(QueueState((chosen,), next_qid=2)), 1, UPLOAD, OTHER)
    kept = swap_for_album_track(queued, MATCH).state[QueueState].items
    assert kept == (chosen, queued[QueueState].items[2])
    pending = radio(CACHED, 2, MIX, OTHER)
    fresh = swap_for_album_track(pending, ANSWER).state
    upload = Similar(replace(THIRD.hit, channel=GUEST.artist), "song")
    duplicate = replace(upload, hit=replace(upload.hit, ref="youtube:other000009"))
    first = radio(CACHED, 1, duplicate)
    removed = send(first, "remove", qid=first[QueueState].items[0].qid).state
    late = swap_for_album_track(radio(removed, 2, UPLOAD), MATCH).state
    assert not late[QueueState].items and not radio(late, 3, UPLOAD)[QueueState].items
    for state in (pending, fresh, radio(fresh, 3, MIX, OTHER)):
        entry, other = state[QueueState].items
        assert entry.ref == CLIP
        if state is not pending:
            moved = state.put(QueueState((other, replace(entry, pinned=True))))
            assert follow(moved, Track(GUEST.ref, "One"))[QueueState].items == ()
        for kept, gone in (((other,), (entry,)), ((), (entry, other))):
            left = refuse_with_songs(state.put(QueueState(kept)), gone)
            if state is pending:
                left = swap_for_album_track(left, ANSWER).state
            assert radio(left, 4, upload)[QueueState].items == ()


def test_a_removed_mix_entry_excludes_an_upload_in_either_reply_order() -> None:
    pending = radio(CACHED, 1, MIX)
    removed = refuse_with_songs(pending.put(QueueState()), pending[QueueState].items)
    known = swap_for_album_track(removed, ANSWER).state
    before = radio(known, 2, THIRD, OTHER)
    after = swap_for_album_track(radio(removed, 2, THIRD, OTHER), ANSWER).state
    live = swap_for_album_track(radio(known, 2, UPLOAD, OTHER), SAME).state
    for state in (before, after, live, radio(live, 3, UPLOAD, OTHER)):
        assert [e.ref for e in state[QueueState].items] == [OTHER.hit.ref]
    saved = radio(BOTH, 1, MIX)
    gone = send(saved, "remove", qid=saved[QueueState].items[0].qid).state
    for end in both_orders(radio(gone, 2, UPLOAD), ANSWER, SAME):
        assert not end[QueueState].items and not radio(end, 3, UPLOAD)[QueueState].items
    queue = QueueState((CHOSEN,), shuffle=True, built_order=("q1",), next_qid=2)
    more = [similar(f"other{n:06d}") for n in range(int(order_by_tempo.AT_END))]
    second = radio(removed.put(queue), 2, UPLOAD, *more)
    candidate = second[QueueState].items[1]
    assert candidate.ref == UPLOAD.hit.ref
    guest = replace(ANSWER, track=replace(GUEST, artist="Artist, Duo"))
    expected = [CHOSEN.ref, *(r.hit.ref for r in more)]
    for pair in ((ANSWER, MATCH), (guest, MATCH), (ANSWER, DIRECT)):
        for first, last in permutations(pair):
            start = swap_for_album_track(second, first).state
            if first is DIRECT:
                assert [e.ref for e in start[QueueState].items] == expected
            left = swap_for_album_track(start, last).state[QueueState]
            assert [e.ref for e in left.items] == expected
            assert left.items[1:-1] == second[QueueState].items[2:]
            assert left.built_order == tuple(e.qid for e in left.items)
    pinned = second.put(QueueState((replace(candidate, pinned=True),), next_qid=3))
    late = swap_for_album_track(pinned, ANSWER).state
    assert swap_for_album_track(late, MATCH).state[QueueState].items[0].pinned
