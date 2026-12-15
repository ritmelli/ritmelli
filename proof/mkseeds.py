import copy
import json
import sys
from pathlib import Path

ADDED = "2026-01-01T00:00:00+00:00"
THUMB = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR42mMwTjsDRAwQCgAktgWVzrvqagAAAABJRU5ErkJggg=="
)
COMMON = {
    "telemetry": {"choice": "off", "text_version": "2"},
    "mix": {"volume": 0.216},
    "window": {"chromeless": True, "welcome_seen": True},
}


def record(rid, title, **extra):
    base = {"id": rid, "title": title, "duration": 200.0, "youtube_id": None, "thumb": None, "channel": None,
            "added": ADDED}
    return base | extra


def entry(qid, ref, title, **extra):
    return {"qid": qid, "ref": ref, "title": title, "duration": 200.0} | extra


def seed(shelf, track, items, at=80.0, status="playing", **more):
    out = {
        "library": {"shelf": shelf},
        "playback": {"track": track, "status": status, "anchor": {"frame": 0, "seconds": at}} if track else
        {"track": None, "status": "idle"},
        "queue": {"items": items, "next_qid": len(items) + 1},
    }
    out.update(copy.deepcopy(COMMON))
    out.update(more)
    return out


SHELF = [record("r1", "One"), record("r2", "Two"), record("r3", "Three")]
THREE = {"ref": "shelf:r3", "title": "Three", "duration": 200.0, "thumb": THUMB}
NINE_SIMILAR = entry("q2", "youtube:bbbbbbbbbbb", "Nine", similar=True, video="bbbbbbbbbbb", seed_title="Two")
CHOSEN = [entry("q0", "shelf:r1", "One"), entry("q1", "shelf:r2", "Two")]
NINE_RECORD = record("r9", "Nine", youtube_id="bbbbbbbbbbb")

fila = seed(SHELF, THREE, [*CHOSEN, NINE_SIMILAR])
fila["queue"]["next_qid"] = 3

salva = seed([*SHELF, NINE_RECORD], THREE, [entry("q0", "youtube:bbbbbbbbbbb", "Nine", similar=True,
                                                   video="bbbbbbbbbbb", seed_title="Three")])

fourteen = [entry(f"q{n}", "shelf:r1" if n % 2 == 0 else "shelf:r2", "One" if n % 2 == 0 else "Two")
            for n in range(14)]
nine_last = entry("q14", "youtube:bbbbbbbbbbb", "Nine", similar=True, video="bbbbbbbbbbb", seed_title="Two")
cheia = seed([SHELF[0], SHELF[1], NINE_RECORD],
             {"ref": "youtube:bbbbbbbbbbb", "title": "Nine", "duration": 200.0, "thumb": THUMB,
              "video": "bbbbbbbbbbb"},
             [*fourteen, nine_last])
cheia["queue"]["next_qid"] = 15

vazio = seed([], None, [])
vazio["queue"]["next_qid"] = 0
um = seed([], None, [entry("q0", "youtube:aaaaaaaaaaa", "One")])
um["queue"]["next_qid"] = 1

PLAN = {
    "beat": True, "at": 20.0, "start": 0.0, "cross": 22.0, "speed": 1.017, "held": 2.0, "ramp": 2.0,
    "lift": -0.017, "fade_out": 8.0, "fade_in": 1.0, "hold_out": 0.5, "in_level": 0.5, "full_at": 4.0,
    "bass": None, "grid_out": {"bpm": 120.0, "period": 0.5, "phase": 10.0, "start": 10.0, "end": 30.0},
    "grid_in": None, "reason": None, "speed_out": 0.98,
}


def kord(n, title, **extra):
    return {"id": f"r{n}", "title": title, "duration": 40.0, "youtube_id": None, "thumb": None,
            "channel": "KORDHELL", "added": ADDED} | extra


def kord_track(n, title):
    return {"ref": f"shelf:r{n}", "title": title, "duration": 40.0, "channel": "KORDHELL", "thumb": None}


crossing = {
    "library": {"shelf": [kord(1, "One"), kord(2, "Two", album_title="Album Two"), kord(3, "Three")]},
    "playback": {"track": kord_track(2, "Two"), "status": "playing", "anchor": {"frame": 0, "seconds": 5.0}},
    "queue": {"items": [], "history": [kord_track(1, "One")], "next_qid": 0},
    "transition": {"stage": "overlap", "done": PLAN},
}
crossing.update(copy.deepcopy(COMMON))


def tempo(bpm):
    return {"start": float(bpm), "end": float(bpm)}


DAYS = record("r1", "The Days (NOTION Remix)", channel="CHRYSTAL", tempo=tempo(128), duration=223.0)
PROTO_QUEUE = [
    ("Sultans Of Swing", "Dire Straits", 148, 347, False),
    ("Overdose", "なとり", 128, 193, True),
    ("MURDER IN MY MIND", "KORDHELL", 120, 145, True),
    ("Provenza", "KAROL G", 111, 226, True),
    ("Watermelon Sugar", "Harry Styles", 95, 174, True),
    ("Without Me", "Eminem", 112, 298, True),
]
proto_items = []
for n, (title, artist, bpm, dur, similar) in enumerate(PROTO_QUEUE):
    video = f"proto{n:06d}"
    extra = {"channel": artist, "tempo": tempo(bpm), "duration": float(dur), "video": video}
    if similar:
        extra |= {"similar": True, "seed_title": "The Days (NOTION Remix)"}
    proto_items.append(entry(f"q{n}", f"youtube:{video}", title, **extra))
proto = seed([DAYS], {"ref": "shelf:r1", "title": "The Days (NOTION Remix)", "duration": 223.0,
                      "channel": "CHRYSTAL", "thumb": THUMB, "tempo": tempo(128)}, proto_items, at=102.0)
proto["queue"]["next_qid"] = len(proto_items)

LONG = "Strings of Life (Derrick May Original Mix) [Remastered 2024 Edition]"
tall = copy.deepcopy(fila)
tall["library"]["shelf"][2] = record("r3", LONG, channel="Rhythim Is Rhythim", tempo=tempo(124))
tall["playback"]["track"] = {"ref": "shelf:r3", "title": LONG, "duration": 200.0, "thumb": THUMB,
                             "channel": "Rhythim Is Rhythim", "tempo": tempo(124)}

alerta = copy.deepcopy(fila)
alerta["library"]["youtube_down"] = True
alerta_sem = copy.deepcopy(alerta)
alerta_sem["playback"] = {"track": None, "status": "idle"}

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for name, seeded in {"fila": fila, "salva": salva, "cheia": cheia, "vazio": vazio, "um": um,
                     "crossing": crossing, "proto": proto, "tall": tall, "alerta": alerta,
                     "alerta-sem": alerta_sem}.items():
    (out / f"{name}.json").write_text(json.dumps(seeded, indent=1, ensure_ascii=False), "utf-8")
print("SEEDS", *sorted(p.name for p in out.iterdir()))
