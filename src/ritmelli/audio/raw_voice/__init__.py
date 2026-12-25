"""The raw voice of a session: the microphone before the music, and when it may leave.

Nothing said during a mute, or into another microphone, goes out. Whoever reads the ring
sees a mute late, so the gate holds each block until no mute can be on its way, and
drops what it holds when one shows.
"""
