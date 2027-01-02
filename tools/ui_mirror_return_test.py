import pytest
from ui_mirror_test import ran

pytestmark = pytest.mark.timeout(20)


def test_a_piece_hears_as_the_state_gets_old_and_as_the_first_new_one_comes() -> None:
    told = ran("""
let drawn = [];
mirror.subscribe(() => drawn.push(mirror.old ? "old" : "new"));
async function hears(name, seconds) {
  await pass(seconds);
  say(name, drawn);
  drawn = [];
}
await pass(1);
drawn = [];
show(false);
const sending = sends();
await hears("leaves", 60);
say(await sending);
slow = 5000;
show(true);
await hears("is back", 4);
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
        ["leaves", ["old"]],
        ["done"],
        ["is back", ["old", "old"]],
        ["has the state of now", ["new"]],
        ["leaves, on the pc", []],
    ]
