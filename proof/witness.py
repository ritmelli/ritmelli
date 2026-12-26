"""A process of its own, on the same kind of thread as the sound. It sleeps as the sound does and
writes down each time it was kept from running, so a stop of the whole machine shows here too.
Usage: witness.py <file>. It ends when its standard input closes."""
import sys
import threading
import time

if sys.platform == "win32":
    from ritmelli.ports.realtime.run import sound_thread

    sound_thread()
ended = threading.Event()
threading.Thread(target=lambda: (sys.stdin.read(), ended.set()), daemon=True).start()
with open(sys.argv[1], "w", encoding="utf-8", buffering=1) as out:
    before = time.perf_counter()
    print(before, before, file=out)
    while not ended.is_set():
        time.sleep(0.002)
        now = time.perf_counter()
        if now - before >= 0.010:
            print(before, now, file=out)
        before = now
