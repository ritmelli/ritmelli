from dataclasses import replace
from itertools import permutations, product

from ritmelli.features.autoplay.on_album_track_failed import album_lookup_failed
from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import ALBUM, VIDEO
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_songs_test import OTHER
from ritmelli.features.autoplay.on_similar_found_test import ASKED, similar
from ritmelli.features.autoplay.on_waited import waited
from ritmelli.features.autoplay.on_waited_failed_test import LOOKUP as RETRY
from ritmelli.features.autoplay.ops import order_by_tempo
from ritmelli.features.autoplay.ops.ask_tempo_test import CHOSEN
from ritmelli.features.autoplay.ops.left_out import known_songs
from ritmelli.features.autoplay.ops.next_hour import next_hour
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.ops.songs import leave_out_songs
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.ops.swap_test import FOUND, HEAD, SAVED
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.kernel import State
from ritmelli.sources import effects
from ritmelli.sources.effects import AlbumTrackFound, FindAlbumTrack, Similar

MIX = Similar(effects.Hit(FOUND.ref, "One", 200.0, "Artist Channel", None), None)
SONG = replace(MIX, kind="song")
ROW = replace(MIX, kind="video")
TRACK = effects.AlbumTrack(ALBUM, "One", "Artist", None, 200.0)
GUEST = replace(TRACK, ref="youtube:album000002", artist="Artist, Guest")
ANSWER = AlbumTrackFound(FindAlbumTrack(MIX.hit, None), TRACK)
THIRD = Similar(replace(MIX.hit, ref="youtube:third000001", channel="Artist"), "song")
UPLOAD = Similar(replace(THIRD.hit, channel="Artist Topic"), None)
MATCH = replace(ANSWER, of=FindAlbumTrack(UPLOAD.hit, None))
DUO = replace(MATCH, track=replace(GUEST, artist="Duo"))
DIRECT = replace(MATCH, track=replace(TRACK, ref=FOUND.ref))
SAME = replace(MATCH, track=replace(TRACK, ref="youtube:album000003"))
EMPTY = SAVED.put(QueueState())
CACHED = EMPTY.put(AutoplayState(looked_up=(VideoAlbumTrack(ALBUM, GUEST),)))


def radio(state: State, number: int, *rows: Similar) -> State:
    seed = Track(f"youtube:seed{number:07d}", "Next")
    found = effects.SimilarFound(replace(ASKED, ref=seed.ref), rows)
    return similar_found(follow(state, seed), found).state


def reply(state: State, *answers: AlbumTrackFound) -> State:
    for answer in answers:
        state = swap_for_album_track(state, answer).state
    return state


def test_a_saved_clip_uses_its_video_for_lookup_and_queue_order() -> None:
    rows = (Similar(replace(MIX.hit, ref=VIDEO.ref), "upload"), ROW)
    listed = SAVED.put(AutoplayState(found=rows, refused=(VIDEO.ref,)))
    asked = similar_found(listed, effects.SimilarFound(ASKED, (MIX,)))
    assert asked.state[AutoplayState].found == (ROW,)
    assert asked.effects == (FindAlbumTrack(MIX.hit, "video"),)
    queue = (HEAD, VIDEO)
    ordered = SAVED.put(QueueState(queue)).put(AutoplayState(found=rows))
    assert next_hour(ordered, queue, len(queue)) == [VIDEO, HEAD]
    assert unanswered(ordered) == {HEAD.ref, VIDEO.ref}
    loop = (VideoAlbumTrack(FOUND.ref, TRACK), VideoAlbumTrack(ALBUM, DIRECT.track))
    answered = AutoplayState(found=rows, looked_up=loop)
    assert unanswered(ordered.put(answered)) == {VIDEO.ref}
    album, other = swap(ordered, FOUND.ref, TRACK)[QueueState].items
    assert (album.ref, album.video, other) == (ALBUM, None, VIDEO)
    heard = leave_out_songs(SAVED, (HEAD,))
    for other in (album, replace(HEAD, channel=None)):
        assert not reply(heard.put(QueueState((other,))), ANSWER)[QueueState].items
    pin = replace(HEAD, qid="q3", ref=THIRD.hit.ref, pinned=True)
    pinned = SAVED.put(QueueState((HEAD, pin)))
    assert swap(pinned, FOUND.ref, TRACK)[QueueState].items == (pin,)
    chosen = replace(HEAD, qid="q4", similar=False)
    mixed = SAVED.put(QueueState((album, chosen)))
    assert known_songs(mixed) == {ALBUM}
    assert radio(mixed, 2, SONG)[QueueState].items == (chosen,)
    for found in ((), (SONG,), (MIX,)):
        back = SAVED.put(AutoplayState(found=found))
        assert not unanswered(back) and swap(back, FOUND.ref, TRACK) == back


def test_a_song_confirmed_by_the_next_radio_needs_no_swap_or_retry() -> None:
    for base, expected in ((State(), ALBUM), (EMPTY, FOUND.ref)):
        cached = radio(reply(base, ANSWER), 1, MIX)
        assert cached[QueueState].items[0].ref == expected
        assert not unanswered(cached.put(QueueState()))
        confirm = effects.SimilarFound(ASKED, (OTHER, SONG))
        new = similar_found(radio(base, 1, MIX), confirm).state
        assert new[AutoplayState].found == (SONG, OTHER)
        entry, other = new[QueueState].items
        moved = new.put(QueueState((other, replace(entry, pinned=True)), next_qid=2))
        for q in (new, radio(moved, 2, OTHER)):
            assert reply(q, ANSWER)[QueueState] == q[QueueState]
            failed = album_lookup_failed(q, effects.AlbumTrackFailed(ANSWER.of, "miss"))
            assert ANSWER.of not in waited(failed.state, RETRY).effects


def test_previous_and_pins_keep_their_recording_in_either_reply_order() -> None:
    listed = similar_found(EMPTY, effects.SimilarFound(ASKED, (MIX, UPLOAD)))
    assert listed.effects == (ANSWER.of, MATCH.of)
    clip, upload = listed.state[QueueState].items
    back = listed.state.put(QueueState((HEAD, upload), played=(clip.ref,)))
    pin = replace(clip, pinned=True)
    moved = listed.state.put(QueueState((upload, pin), next_qid=2))
    ordinary = listed.state.put(QueueState((replace(upload, pinned=True), clip)))
    confirmed = replace(upload, kind="song", pinned=True)
    chosen = back.put(QueueState((confirmed, HEAD)))
    past = radio(EMPTY.put(QueueState(played=(clip.ref,))), 2, UPLOAD)
    coming = (replace(clip, channel="Artist"), replace(HEAD, ref=FOUND.ref))
    ahead = find_next(back.put(QueueState(coming, played=(upload.ref,)))).state
    for pair in permutations((ANSWER, MATCH)):
        (only,) = reply(ordinary, *pair)[QueueState].items
        assert only.qid == upload.qid and only.pinned and only.ref == ALBUM
        assert reply(leave_out_songs(back, (HEAD,)), *pair)[QueueState].items == (HEAD,)
        assert reply(chosen, *pair)[QueueState].items == (confirmed,)
        for first in (clip, replace(clip, ref="youtube:link", video=clip.ref[8:])):
            playing = went_ahead(listed.state.put(QueueState((first, upload))))
            assert playing and not reply(playing.state, *pair)[QueueState].items
        assert not reply(past, *pair)[QueueState].items
        assert not reply(ahead, *pair)[QueueState].items
        assert not reply(leave_out_songs(ahead, (HEAD,)), *pair)[QueueState].items
    assert not reply(past, ANSWER, SAME)[QueueState].items
    bare = replace(ANSWER, track=replace(TRACK, artist=None))
    assert not reply(past, MATCH, bare)[QueueState].items
    for rows, match in product(permutations((MIX, UPLOAD)), (MATCH, SAME, DIRECT)):
        answer = replace(ANSWER, track=DIRECT.track) if match is DIRECT else ANSWER
        for answers in permutations((answer, match)):
            live = reply(radio(EMPTY, 1, *rows), *answers)
            for q in (live, radio(live, 2, *rows)):
                (kept,) = q[QueueState].items
                assert kept.ref == FOUND.ref
                gone = refuse_with_songs(q.put(QueueState()), (kept,))
                assert not radio(gone, 3, *rows)[QueueState].items
    for match in (MATCH, SAME, replace(MATCH, track=replace(TRACK, artist="Duo"))):
        for answers in permutations((ANSWER, match)):
            assert reply(radio(moved, 2, UPLOAD), *answers)[QueueState].items == (pin,)
    known = reply(radio(moved, 2, THIRD), ANSWER)
    assert known[QueueState].items == radio(known, 3, THIRD)[QueueState].items == (pin,)
    offer = radio(known, 3, UPLOAD)
    saved, other = reply(offer, DUO)[QueueState].items
    assert (saved, other.ref) == (pin, GUEST.ref)
    assert other.qid == offer[QueueState].items[1].qid
    copy = Similar(replace(OTHER.hit, ref=ALBUM), "song")
    cached = radio(known.put(QueueState()), 3, copy, THIRD, MIX)
    assert [e.ref for e in cached[QueueState].items] == [FOUND.ref]


def test_remove_and_clear_follow_cached_matches_beyond_the_first_album() -> None:
    base = radio(CACHED.put(QueueState(played=(GUEST.ref,))), 1, UPLOAD, OTHER)
    assert reply(base, MATCH)[QueueState].items == base[QueueState].items[1:]
    upload = Similar(replace(THIRD.hit, channel=GUEST.artist), "song")
    first = radio(CACHED, 1, Similar(replace(upload.hit, ref=OTHER.hit.ref), "song"))
    gone = refuse_with_songs(first.put(QueueState()), first[QueueState].items)
    late = reply(radio(gone, 2, UPLOAD), MATCH)
    assert not late[QueueState].items and not radio(late, 3, UPLOAD)[QueueState].items
    pending = radio(CACHED, 2, MIX, OTHER)
    fresh = reply(pending, ANSWER)
    for state in (pending, fresh, radio(fresh, 3, MIX, OTHER)):
        entry, other = state[QueueState].items
        assert entry.ref == FOUND.ref
        if state is not pending:
            moved = state.put(QueueState((other, replace(entry, pinned=True))))
            assert not follow(moved, Track(GUEST.ref, "One"))[QueueState].items
        for kept, gone in (((other,), (entry,)), ((), (entry, other))):
            left = refuse_with_songs(state.put(QueueState(kept)), gone)
            if state is pending:
                left = reply(left, ANSWER)
            assert not radio(left, 4, upload)[QueueState].items


def test_late_album_matches_leave_shuffle_and_refill_the_gap() -> None:
    pending = radio(CACHED, 1, MIX)
    gone = refuse_with_songs(pending.put(QueueState()), pending[QueueState].items)
    assert not reply(radio(gone, 2, THIRD), ANSWER)[QueueState].items
    queue = QueueState((CHOSEN,), shuffle=True, built_order=("q1",), next_qid=2)
    more = [similar(f"other{n:06d}") for n in range(int(order_by_tempo.AT_END))]
    second = radio(gone.put(queue), 2, UPLOAD, *more)
    candidate = second[QueueState].items[1]
    assert candidate.ref == UPLOAD.hit.ref
    expected = [CHOSEN.ref, *(r.hit.ref for r in more)]
    assert [e.ref for e in reply(second, DIRECT)[QueueState].items] == expected
    for match in (MATCH, DIRECT, SAME):
        for answers in permutations((ANSWER, match)):
            end = reply(second, *answers)
            left = end[QueueState]
            assert radio(end, 3, UPLOAD)[QueueState].items == (CHOSEN,)
            assert [e.ref for e in left.items] == expected
            assert left.items[1:-1] == second[QueueState].items[2:]
            assert left.built_order == tuple(e.qid for e in left.items)
    pinned = second.put(QueueState((replace(candidate, pinned=True),), next_qid=3))
    assert reply(pinned, ANSWER, MATCH)[QueueState].items[0].pinned
