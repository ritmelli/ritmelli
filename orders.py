"""Drawn orders of events around saves. After each save: a save that went well left each
choice and what it read last; the notice is on exactly while the next start would not
get a choice, when nothing changed the file after the last reading; the wait ended."""
import json, random, sys
from pathlib import Path
sys.argv = [sys.argv[0], *sys.argv[1:]]
source = Path(__file__).with_name("holds.py").read_text("utf-8").split("\nfor group in (")[0]
exec(compile(source, "holds", "exec"))

NAMES = {VOLUME: [0.1, 0.4, 0.7], LEVEL: [False, True], AUTO: [False, True]}
AT = {VOLUME: lambda s: s[0], AUTO: lambda s: s[1], LEVEL: lambda s: s[2]}
counts = dict.fromkeys(("saves", "failed", "notice", "lost", "late", "after", "torn", "left"), 0)


def order(seed):
    draw, slow = random.Random(seed), random.Random(-seed)
    with World() as w:
        def theirs():
            w.put({n: draw.choice(v) for n, v in NAMES.items() if draw.random() < 0.6} | {"mix.new": draw.randint(0, 9)})
        theirs()
        a = w.session()
        mine = w.values()
        choices = {n: v for n, v in mine.items() if n in NAMES}
        for _ in range(draw.randint(2, 6)):
            if draw.random() < 0.5:
                theirs()
            w.denied = set()
            w.read_s, w.fsync_s = draw.choice([0, 0.0002, 0.005]), draw.choice([0, 0.001, 0.009])
            w.swap_s, w.oversleep_s = slow.choice([0, 0.0005, 0.005]), slow.choice([0, 0.0005, 0.005])
            late = slow.choice([None, slow.randint(50, 99)])
            changes = {draw.randint(1, 12): draw.choice(["swap", "fsync", "sleep"]) for _ in range(draw.randint(0, 3))}
            refused = draw.choice([0, 0, 1, 5, 200])
            torn = draw.random() < 0.15
            unread = draw.choice([None, None, None, "all", "first", "last"])
            disk_full = draw.random() < 0.15
            seen = {"swap": 0, "fsync": 0, "sleep": 0, "read": 0}
            after = {"changed": False, "last": None}

            def step(kind):
                seen[kind] += 1
                if changes.get(seen[kind]) == kind or kind == "swap" and seen[kind] == late:
                    theirs()
                    after["changed"] = True

            def swap():
                step("swap")
                if seen["swap"] <= refused:
                    refuse()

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
                if not deny:
                    with real["open"](w.file) as file:
                        after["last"] = json.loads(file.read())["values"]
                    after["changed"] = False

            w.on_swap, w.on_fsync, w.on_read = swap, fsync, read
            w.on_sleep = lambda: step("sleep")
            before, w.fsyncs, w.swaps = w.now, [], []
            name = draw.choice([*NAMES])
            value = draw.choice(NAMES[name])
            choices[name] = mine[name] = value
            said = w.save(a, name, value)
            w.on_swap = w.on_fsync = w.on_read = w.on_sleep = None
            w.denied = set()
            counts["saves"] += 1
            counts["failed"] += said != "saved"
            took = w.now - before
            ends = 1.0 + 3 * w.read_s + 3 * w.fsync_s + 2 * w.swap_s + w.oversleep_s + 0.0101
            counts["after"] += any(each > w.fsyncs[0] + w.fsync_s + 1.0 for each in w.fsyncs[1:])
            counts["late"] += took > ends
            w.read_s = w.swap_s = w.oversleep_s = 0
            text = w.file.read_text("utf-8")
            try:
                got = json.loads(text)["values"]
            except ValueError:
                counts["torn"] += 1
                continue
            counts["left"] += len([*w.file.parent.glob("*.tmp")])
            if said == "saved":
                lost = any(got.get(n) != v for n, v in mine.items())
                if after["last"] is not None and not after["changed"] and unread is None:
                    lost = lost or got != {**after["last"], **mine}
                counts["lost"] += lost
            if said == "saved" or (after["last"] is not None and not after["changed"]):
                start = w.start()
                behind = any(AT[n](start) != v for n, v in choices.items())
                counts["notice"] += behind != bool(w.told and w.told[-1])


first, orders = int(sys.argv[1]), int(sys.argv[2])
for seed in range(first, first + orders):
    order(seed)
print(orders, "orders", counts, "code:", Path(run.__file__).parents[3])
