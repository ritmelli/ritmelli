from dataclasses import replace
from string import ascii_letters, digits

from ritmelli.features.session.offer_session import INVITE, OfferSession
from ritmelli.features.session.on_session_ended_test import LOUD
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, Rejected, Result, message
from ritmelli.ports.invite.effects import FindInvite
from ritmelli.testing import run, sent

SENT = sent(OfferSession)
MADE_BY_THE_SERVER = "-AMZ_amz-AMZ_amz-AMZ_amz-AMZ_amz-AMZ_059amz"
SHORTEST = "z" * 22
LONGEST = "0" * 64
LONGEST_MIXED = "-AM0zZ_9aM-Aa_Zz90A9_aMz-0ZaM0A-Zz_9z-Z0_AaM9_9Aa0-ZMzMaA0_z9Z-m"
READY = SessionState(ready=True)
ON = Current("There", "on", voice=True)
OVER = message("ritmelli.features.session", "session.ended.idle", name="There")
USED = message("ritmelli.features.session", "session.invite_refused")
SILENT = message("ritmelli.features.session", "session.invite_unreached")
AFTER = SessionState(ready=True, ended=OVER)
DURING = SessionState(ready=True, voice_ready=True, current=ON)
WAITS = Offer(LONGEST)
FOUND = Offer(LONGEST, "Here", "Ana")
SPENT = Offer(LONGEST, error=USED)
UNHEARD = Offer(LONGEST, error=SILENT)
HEARD = replace(READY, voice_ready=True)
LEFT = replace(AFTER, voice_ready=True)
MUTE = replace(READY, current=ON)


def asks(invite: str, rest: SessionState, lookup_id: int = 1) -> Outcome[Result]:
    offer = Offer(invite, lookup_id=lookup_id)
    asked = LOUD.put(replace(rest, offer=offer, next_lookup_id=lookup_id + 1))
    return Outcome(asked, effects=(FindInvite(invite, lane="session.offer"),))


def takes(link: str, rest: SessionState, offer: Offer | None) -> None:
    before = LOUD.put(replace(rest, offer=offer))
    assert run(before, OfferSession(link)) == asks(link, replace(rest, ended=None))


def refuses(text: str, rest: SessionState, offer: Offer | None) -> None:
    kept = LOUD.put(replace(rest, offer=offer))
    refused = Outcome[Result](kept, rejected=Rejected("session.bad_invite"))
    assert run(kept, OfferSession(text)) == refused


def test_a_link_takes_the_screen_and_only_its_place_is_asked() -> None:
    assert run(LOUD.put(READY), SENT) == asks(SENT.invite, READY)
    found = Offer(SENT.invite, "Here", "Ana")
    joined = SessionState(ready=True, voice_ready=True, offer=found, current=ON)
    whole = OfferSession(MADE_BY_THE_SERVER)
    assert run(LOUD.put(joined), whole) == asks(whole.invite, joined)
    alone = SessionState(ready=True, offer=found)
    assert run(LOUD.put(alone), whole) == asks(whole.invite, READY)
    looking = SessionState(ready=True, offer=Offer(LONGEST), ended=OVER)
    assert run(LOUD.put(looking), OfferSession(SHORTEST)) == asks(SHORTEST, READY)
    failed = SessionState(ready=True, offer=Offer(SHORTEST, error=USED), ended=OVER)
    assert run(LOUD.put(failed), OfferSession(LONGEST)) == asks(LONGEST, READY)
    cut = MADE_BY_THE_SERVER[:-1]
    second = asks(whole.invite, READY, 2)
    assert run(asks(f"{cut}Z", READY).state, whole) == second
    other = f"A{whole.invite[1:]}"
    assert run(asks(other, READY).state, whole) == second
    assert run(asks(cut, READY).state, whole) == second
    before_cut = asks(whole.invite, READY).state
    assert run(before_cut, OfferSession(cut)) == asks(cut, READY, 2)
    takes("__AMZ--amz__059--AMZ_amz_-", AFTER, None)
    takes("-_zma_ZMA--950__zma--ZMA__", DURING, None)
    takes("__AMZ--amz__059--AMZ_amz_-", DURING, WAITS)
    takes("-_zma_ZMA--950__zma--ZMA__", AFTER, FOUND)
    takes(SENT.invite, DURING, SPENT)
    takes(SHORTEST, AFTER, UNHEARD)
    takes(MADE_BY_THE_SERVER, DURING, UNHEARD)
    takes(LONGEST_MIXED, READY, None)
    takes(SENT.invite, HEARD, None)
    takes(SHORTEST, LEFT, WAITS)
    takes(SENT.invite, HEARD, FOUND)
    takes(SHORTEST, LEFT, SPENT)
    takes(SENT.invite, MUTE, UNHEARD)


def test_the_link_on_the_screen_is_asked_again_only_after_a_failure() -> None:
    looking = SessionState(ready=True, offer=Offer(SENT.invite), current=ON)
    assert run(LOUD.put(looking), SENT) == Outcome(LOUD.put(looking))
    asked = asks(SENT.invite, READY).state
    assert run(asked, SENT) == Outcome(asked)
    found = Offer(SENT.invite, "Here", "Ana")
    shown = SessionState(ready=True, offer=found, ended=OVER)
    assert run(LOUD.put(shown), SENT) == Outcome(LOUD.put(shown))
    failed = Offer(SENT.invite, error=USED, lookup_id=7)
    used = replace(AFTER, offer=failed, next_lookup_id=8)
    assert run(LOUD.put(used), SENT) == asks(SENT.invite, READY, 8)
    silent = replace(used, offer=replace(failed, error=SILENT))
    assert run(LOUD.put(silent), SENT) == asks(SENT.invite, READY, 8)
    joined = SessionState(ready=True, voice_ready=True, offer=found, current=ON)
    assert run(LOUD.put(joined), SENT) == Outcome(LOUD.put(joined))
    again = replace(joined, offer=Offer(SENT.invite, error=USED))
    assert run(LOUD.put(again), SENT) == asks(SENT.invite, again)
    unheard = replace(joined, offer=Offer(SENT.invite, error=SILENT))
    assert run(LOUD.put(unheard), SENT) == asks(SENT.invite, unheard)
    takes(SENT.invite, READY, Offer(SENT.invite, error=USED))
    takes(SENT.invite, AFTER, Offer(SENT.invite, error=SILENT))
    alone = LOUD.put(replace(READY, offer=found))
    assert run(alone, SENT) == Outcome(alone)
    ended = LOUD.put(replace(AFTER, offer=Offer(SENT.invite)))
    assert run(ended, SENT) == Outcome(ended)
    asking = LOUD.put(replace(DURING, offer=Offer(SENT.invite)))
    assert run(asking, SENT) == Outcome(asking)
    before_a_decline = run(LOUD.put(READY), SENT)
    assert run(LOUD.put(READY), SENT).effects[0] is not before_a_decline.effects[0]
    takes(LONGEST, HEARD, SPENT)
    takes(LONGEST, LEFT, UNHEARD)


def test_a_link_before_sessions_open_or_with_no_invite_is_refused() -> None:
    off = LOUD.put(SessionState(voice_ready=True, ended=OVER))
    closed: Outcome[Result] = Outcome(off, rejected=Rejected("session.not_ready"))
    assert run(off, SENT) == closed
    assert run(off, OfferSession("")) == closed
    asking = SessionState(ready=True, offer=Offer(LONGEST, "Here", "Ana"), current=ON)
    on = LOUD.put(asking)
    refused: Outcome[Result] = Outcome(on, rejected=Rejected("session.bad_invite"))
    assert run(on, OfferSession("z" * 21)) == refused
    assert run(on, OfferSession("0" * 65)) == refused
    assert run(on, OfferSession("saturday:0123456789abcdef")) == refused
    assert run(on, OfferSession("sábado-0123456789abcdef")) == refused
    assert run(on, OfferSession("\u212a" * 22)) == refused
    assert run(on, OfferSession("\u017f" * 22)) == refused
    assert run(on, OfferSession(f"{SENT.invite}\n")) == refused
    over = LOUD.put(SessionState(ready=True, ended=OVER))
    assert run(over, OfferSession(f"{SENT.invite}/")) == replace(refused, state=over)
    refuses(f"{SENT.invite}?x=1", READY, WAITS)
    refuses(f"{SENT.invite}#now", AFTER, WAITS)
    refuses(f"{SENT.invite}&x=1", DURING, WAITS)
    refuses(f"{SENT.invite}.", READY, SPENT)
    refuses(f"{SENT.invite}=", AFTER, SPENT)
    refuses(f"{SENT.invite} ", DURING, SPENT)
    refuses(f" {SENT.invite}", READY, UNHEARD)
    refuses(f"\ufeff{SENT.invite}", AFTER, UNHEARD)
    refuses(f"{SENT.invite}\u200b", DURING, UNHEARD)
    refuses(f'"{SENT.invite}"', READY, FOUND)
    refuses(f"%73{SENT.invite[1:]}", AFTER, FOUND)
    refuses("saturday 0123456789abcdef", DURING, FOUND)
    refuses(f"ritmelli://session/{SENT.invite}", READY, None)
    refuses(f"/{SENT.invite}", AFTER, None)
    refuses(f"x:{SENT.invite}", DURING, None)
    refuses("", READY, None)
    taken = {each for each in map(chr, range(0x110000)) if INVITE.fullmatch(each * 22)}
    assert taken == {*ascii_letters, *digits, "_", "-"}
    refuses("", HEARD, WAITS)
    refuses("", LEFT, FOUND)
    refuses("", MUTE, SPENT)
    refuses("", AFTER, UNHEARD)
