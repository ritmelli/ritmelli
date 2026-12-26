"""Throwaway, never merged. With PROOF_LOG it writes each ask for the lock, each release
and each page opened in the browser. PROOF_HOLD_S holds the writer of the journal, and
PROOF_NO_TURN takes out the timer of the error dialog. It also counts the beats of that
timer, in memory while they come, and writes one line at each beat that finds the thread
ended. With none of them it does nothing."""

import os
import time
import webbrowser

from ritmelli.diagnostics import journal
from ritmelli.machine import error_dialog, single_instance


def _say(text: str) -> None:
    with open(os.environ["PROOF_LOG"], "a", encoding="utf-8") as out:
        out.write(f"{time.time():.3f} {os.getpid()} {text}\n")


def plant() -> None:
    claim, run = single_instance.claim, journal.Journal._run
    release, browse = single_instance.Claim.release, webbrowser.open
    turns, gone = error_dialog.let_threads_run, []

    def told_claim(name, /):
        held = claim(name)
        _say("claim free" if held else "claim taken")
        if held:
            held.ours = True
        return held

    def told_release(held):
        release(held)
        gone.append(time.time())
        if getattr(held, "ours", False):
            _say("release")

    def held_run(made):
        _say("writer starts")
        time.sleep(float(os.environ.get("PROOF_HOLD_S") or 0))
        run(made)
        _say("writer done")

    def told_turns(until, /):
        join, beats = until.join, []

        def beat(timeout=None):
            beats.append(time.time())
            join(timeout)
            if not until.is_alive():
                late = sum(at > gone[-1] for at in beats)
                _say(f"last beat {len(beats)}, {late} after the lock went")

        until.join = beat
        turns(until)
        _say(f"timer {'on' if error_dialog._kept_for_windows else 'off'}")

    def told_browse(url, *more):
        _say(f"browser {url}")
        return browse(url, *more)

    single_instance.claim = told_claim
    single_instance.Claim.release = told_release
    journal.Journal._run = held_run
    webbrowser.open = told_browse
    error_dialog.let_threads_run = told_turns
    if os.environ.get("PROOF_NO_TURN"):
        error_dialog.let_threads_run = lambda until: _say("no timer")


if os.environ.get("PROOF_LOG"):
    plant()
