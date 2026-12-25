from ritmelli.audio.effects import StopDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.storage.effects import AudioMissing, FindAudio


def test_a_record_with_no_audio_file_leaves_the_deck_and_says_what_to_do() -> None:
    deck = State().put(PlaybackState(Track("shelf:mock:missing", "Gone")))
    event = AudioMissing(FindAudio("mock:missing"))
    why = {"title": "Gone"}
    text = 'Couldn\'t play "Gone" (no audio file). Delete the record and download it again.'
    assert audio_missing(deck, event) == Outcome(
        State().put(PlaybackState(error=Message("queue.audio_missing", why, text))),
        effects=(StopDeck(lane="deck.load"),),
        events=(DeckChanged(moved=True),),
        rejected=Rejected("queue.audio_missing", **why),
    )
