"""Drawn orders of events around saves. After each save: a save that went well left each
choice and what it read last; the notice is on exactly while the next start would not
get a choice, when nothing changed the file after the last reading; the wait ended.
"gone" counts the contents that the run neither opened nor wrote last and that a save
wrote over with no copy of them, on a disk with links: it has to be 0. "raced" is the same
for a content that came after the last reading of its try, "nolinks" on a disk with no
links, "twice" a content with two copies and "own" a copy of the file of the run, both
after readings that all went well, so each has to be 0. "unread" is a copy of the file of
the run after a reading that was refused. Nothing changes the file after the swap. A
change of the file while a new copy waits for the swap also changes the copy, since both
are one file until then: such an order is out of "twice"."""
import json, random, sys
from pathlib import Path
sys.argv = [sys.argv[0], *sys.argv[1:]]
source = Path(__file__).with_name("holds.py").read_text("utf-8").split("\nfor group in (")[0]
exec(compile(source, "holds", "exec"))

def raw(path):
    try:
        with real["open"](path, "rb") as file:
            return file.read()
    except FileNotFoundError:
        return None


NAMES = {VOLUME: [0.1, 0.4, 0.7], LEVEL: [False, True], AUTO: [False, True]}
AT = {VOLUME: lambda s: s[0], AUTO: lambda s: s[1], LEVEL: lambda s: s[2]}
counts = dict.fromkeys(("saves", "failed", "notice", "lost", "late", "after", "torn", "left", "gone", "raced", "nolinks", "twice", "own", "unread", "copies"), 0)


def order(seed):
    draw, slow, other = random.Random(seed), random.Random(-seed), random.Random(f"damage {seed}")
    links = other.random() < 0.8
    with World() as w:
        def no_links():
            if not links:
                raise OSError(22, "no links")

        w.on_link = no_links
        opened = [False]

        def theirs():
            kind = other.choice(["good"] * 3 + ["cut", "cut 2", "empty", "newer"])
            if opened[0] and kind != "good":
                w.damage({"cut": b'{"version": 1, "val', "cut 2": b'{"vers', "empty": b"", "newer": b'{"version": 2, "values": {"mix.volume": 0.9}}'}[kind])
                return
            w.put({n: draw.choice(v) for n, v in NAMES.items() if draw.random() < 0.6} | {"mix.new": draw.randint(0, 9)})
        theirs()
        a = w.session()
        opened[0] = True
        own, clean = raw(w.file), True
        mine = w.values()
        choices = {n: v for n, v in mine.items() if n in NAMES}
        for _ in range(draw.randint(2, 6)):
            if draw.random() < 0.5:
                theirs()
            w.denied, w.probing = set(), False
            w.read_s, w.fsync_s = draw.choice([0, 0.0002, 0.005]), draw.choice([0, 0.001, 0.009])
            w.swap_s, w.oversleep_s = slow.choice([0, 0.0005, 0.005]), slow.choice([0, 0.0005, 0.005])
            late = slow.choice([None, slow.randint(50, 99)])
            changes = {draw.randint(1, 12): draw.choice(["swap", "fsync", "sleep"]) for _ in range(draw.randint(0, 3))}
            refused = draw.choice([0, 0, 1, 5, 200])
            torn = draw.random() < 0.15
            unread = draw.choice([None, None, None, "all", "first", "last"])
            disk_full = draw.random() < 0.15
            seen = {"swap": 0, "fsync": 0, "sleep": 0, "read": 0}
            after = {"changed": False, "last": None, "damaged": False, "raced": False, "done": False}
            shared = other.random() < 0.3
            clean = clean and unread is None

            def step(kind):
                nonlocal clean
                seen[kind] += 1
                if after["done"]:
                    return
                if changes.get(seen[kind]) == kind or kind == "swap" and seen[kind] == late:
                    theirs()
                    after["changed"] = after["raced"] = True
                    clean = clean and not w.probing and len(w.copies()) == len(before_copies)

            def swap():
                step("swap")
                if seen["swap"] <= refused and not (shared and w.probing):
                    refuse()
                if w.probing:
                    return
                after["done"] = True
                there = raw(w.file)
                if there is not None and there != own and there not in w.copies():
                    if after["raced"]:
                        counts["raced"] += 1
                    elif links:
                        counts["gone"] += 1
                    else:
                        pending.append(there)

            def fsync(_):
                step("fsync")
                if disk_full:
                    full()
                if torn and seen["fsync"] == 2:
                    refuse()

            def read(name):
                if name != "settings.json":
                    return
                seen["read"] += 1
                deny = unread == "all" or unread == "first" and seen["read"] == 1 or unread == "last" and seen["read"] > 2
                w.denied = {"settings.json"} if deny else set()
                after["raced"] = False
                if not deny:
                    try:
                        found = json.loads(raw(w.file))
                        after["damaged"] = found["version"] != 1
                        after["last"] = {} if after["damaged"] else found["values"]
                    except ValueError:
                        after["last"], after["damaged"] = {}, True
                    after["changed"] = False

            w.on_swap, w.on_fsync, w.on_read = swap, fsync, read
            w.on_sleep = lambda: step("sleep")
            before, w.fsyncs, w.swaps = w.now, [], []
            name = draw.choice([*NAMES])
            value = draw.choice(NAMES[name])
            choices[name] = mine[name] = value
            pending, before_copies = [], w.copies()
            said = w.save(a, name, value)
            counts["nolinks"] += sum(each not in w.copies() for each in pending)
            counts["own" if unread is None else "unread"] += own in w.copies()[len(before_copies):]
            counts["copies"] += len(w.copies()) - len(before_copies)
            own = raw(w.file) if said == "saved" else own
            w.on_swap = w.on_fsync = w.on_read = w.on_sleep = None
            w.denied = set()
            counts["saves"] += 1
            counts["failed"] += said != "saved"
            took = w.now - before
            ends = 1.0 + 3 * w.read_s + 3 * w.fsync_s + 2 * w.swap_s + w.oversleep_s + 0.0101
            counts["after"] += any(each > w.fsyncs[0] + w.fsync_s + 1.0 for each in w.fsyncs[1:])
            counts["late"] += took > ends
            w.read_s = w.swap_s = w.oversleep_s = 0
            counts["left"] += len([*w.file.parent.glob("*.tmp")])
            counts["twice"] += clean and len({*w.copies()}) != len(w.copies())
            try:
                found = json.loads(raw(w.file))
                got = found["values"]
            except ValueError:
                counts["torn"] += said == "saved"
                continue
            if found["version"] != 1:
                continue
            if said == "saved":
                lost = any(got.get(n) != v for n, v in mine.items())
                if after["last"] is not None and not after["changed"] and unread is None:
                    lost = lost or got != {**after["last"], **mine}
                counts["lost"] += lost
            if said == "saved" or (after["last"] is not None and not after["changed"] and not after["damaged"]):
                start = w.start()
                behind = any(AT[n](start) != v for n, v in choices.items())
                counts["notice"] += behind != bool(w.told and w.told[-1])


first, orders = int(sys.argv[1]), int(sys.argv[2])
for seed in range(first, first + orders):
    order(seed)
print(orders, "orders", counts, "code:", Path(run.__file__).parents[3])
