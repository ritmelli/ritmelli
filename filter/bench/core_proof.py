"""From the root of the clone, on Linux with g++: `python3 -I core_proof.py <the folder with core_main.cpp>`.

raw_voice.h compiled alone, the rules of core_main.cpp on it, and then on copies with one place changed, which must fail.
It writes only in a folder of its own, and deletes it."""
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BEAT, WAITS = "        area->owner_beat = now;  // before the swap", "        if (now <= waits_until) {"
SWAP = "!RawVoiceShared(area->owner).compare_exchange_strong(holder, id)"
FREE = "RawVoiceShared(area->owner).compare_exchange_strong(owner, 0);"
STORE = "        RawVoiceShared(area->written).compare_exchange_strong(counted, written + 1);"
SAMPLES, BLOCK = "        for (uint32_t i = 0; i < frames; i++) {", "        area->blocks[written %"
PLANTS = {
    "the beat after the swap, the order of Pega": (BEAT, "        //", WAITS, f"{BEAT}\n{WAITS}"),
    "a swap that fails is ignored": (SWAP, f"({SWAP[1:]}, false)"),
    "a take in two steps": (SWAP, "(RawVoiceShared(area->owner).load() != holder || (RawVoiceShared(area->owner).store(id), false))"),
    "the clock read before the swap": (f"            if ({SWAP}", f"            const int64_t early = (int64_t)clock();\n            if ({SWAP}", "INT64_MIN : (int64_t)clock()", "INT64_MIN : early"),
    "one wait for every instance": ("    int64_t waits_until", "    static inline int64_t waits_until"),
    "a free in the middle of a block, and taken back after it": (SAMPLES, f"        RawVoiceShared(area->owner).store(0);\n{SAMPLES}", STORE, f"{STORE} RawVoiceShared(area->owner).store(id);"),
    "a free in two steps": (FREE, "if (RawVoiceShared(area->owner).load() == owner) RawVoiceShared(area->owner).store(0);"),
    "written before the samples": (STORE, "        ", SAMPLES, f"{STORE}\n{SAMPLES}"),
    "written before the block": (STORE, "        ", BLOCK, f"{STORE}\n{BLOCK}"),
    "a write with no area": ("if (!area || frames", "if (frames"),
    "a free with no area": ("if (area && now > waits_until)", "if (now > waits_until)"),
    "a free in the wait with no area": ("} else if (area && ", "} else if ("),
}


def changed(text: str, edits: tuple[str, ...]) -> str:
    for old, new in zip(edits[::2], edits[1::2], strict=True):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text


def compiled(folder: Path, header: str, *flags: str) -> str:
    folder.mkdir(exist_ok=True)
    (folder / "raw_voice.h").write_text(header, "utf-8")
    gcc = ["g++", "-std=c++17", "-Wall", "-Wextra", f"-I{folder}", *flags]
    return subprocess.run(gcc, capture_output=True, text=True).stderr


def main(main_cpp: Path, work: Path) -> int:
    header = Path("filter/raw_voice/raw_voice.h").read_text("utf-8")

    def ran(name: str, text: str, rounds: str, *flags: str) -> subprocess.CompletedProcess[str]:
        said = compiled(work / name, text, *flags, str(main_cpp), "-lpthread", "-o", str(work / name / "core"))
        assert not said, said
        return subprocess.run([work / name / "core", rounds], capture_output=True, text=True)

    (work / "alone.cpp").write_text('#include "raw_voice.h"\n#include "raw_voice.h"\n')
    alone = compiled(work / "alone", header, "-Werror", "-fsyntax-only", str(work / "alone.cpp"))
    print("ok   | the header compiles alone, with no warning" if not alone else f"FAIL | {alone}")
    head = ran("head", header, "8000", "-O2")
    print(head.stdout, end="")
    checked = ran("checked", header, "800", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all")
    print("with the sanitizers |", checked.stdout.splitlines()[-1], checked.stderr[-500:])
    with ThreadPoolExecutor(2) as pool:
        plants = [pool.submit(ran, str(n), changed(header, edits), "8000", "-O2") for n, edits in enumerate(PLANTS.values())]
    seen = 0
    for name, done in zip(PLANTS, (plant.result() for plant in plants), strict=True):
        seen += done.returncode != 0
        said = " / ".join(line for line in done.stdout.splitlines() if line.startswith(("FAIL", "takeover")))
        print(f"{'ok  ' if done.returncode else 'MISS'} | {name}: {said[:230] or f'it ends with {done.returncode}'}")
    bad = bool(alone) or head.returncode or checked.returncode or seen < len(PLANTS)
    print(f"core_proof: {seen} of {len(PLANTS)} plants seen, {'FAILED' if bad else 'ok'}")
    return int(bool(bad))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        sys.exit(main(Path(sys.argv[1]).resolve() / "core_main.cpp", Path(scratch)))
