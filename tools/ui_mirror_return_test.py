import pytest
from ui_mirror_test import ran

pytestmark = pytest.mark.timeout(20)


def test_a_piece_hears_as_the_state_gets_old_and_as_the_first_new_one_comes() -> None:
    told = ran("""
let drawn = [];
mirror.subscribe(() => drawn.push(mirror.away || !mirror.current ? "old" : "new"));
async function hears(name, seconds, sending) {
  await pass(seconds);
  say(name, drawn, await sending ?? "");
  drawn = [];
}
await hears("opens", 1);
show(false);
await hears("leaves", 60, sends());
slow = 5000;
show(true);
await hears("is back", 4, press());
await hears("has the state of now", 2);
[role, slow] = ["pc", 0];
show(false);
show(true);
await pass(1);
drawn = [];
show(false);
await hears("leaves, on the pc", 60);
""")
    assert told == [
        ["opens", ["new", "new", "new"], ""],
        ["leaves", ["old"], "done"],
        ["is back", ["old", "old"], "send.no_reply"],
        ["has the state of now", ["new"], ""],
        ["leaves, on the pc", [], ""],
    ]
