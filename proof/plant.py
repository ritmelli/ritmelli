import json
import sys
from pathlib import Path

QJS = "ui/src/pieces/queue/piece.js"
QCSS = "ui/src/pieces/queue/piece.css"
DESK = "ui/src/layouts/desk.js"
COLS = "ui/src/layouts/desk-columns.css"
HCSS = "ui/src/pieces/hero/piece.css"
PLANTS = {
    "clear_all": (QJS, 'send("clear", { keep_similar: true })', 'send("clear", {})'),
    "shuffle_one": (QJS, "!entry.similar).length < 2;", "!entry.similar).length < 1;"),
    "no_page_keys": ("ui/src/pieces/dock/piece.js", "  pageKeys({ send, mirror, t }, buttons.toggle);\n", ""),
    "no_covered": ("ui/src/pieces/deck/keys.js", "if (!event.repeat && !covered()) toggle();", "if (!event.repeat) toggle();"),
    "press_saved": (QJS, 'pressed?.classList.contains("save") && pressed.ariaDisabled !== "true"',
                    'pressed?.classList.contains("save")'),
    "hide_every_name": (QCSS, "#queue :is(.get > .name, .remove > .name, .remove svg:first-of-type)",
                        "#queue :is(.name, .remove svg:first-of-type)"),
    "fresh_on_phone": (QJS, "const fresh = desk && !items.length", "const fresh = !items.length"),
    "no_open_search": (DESK, '  document.addEventListener("ritmelli:open-search", () => places.queue.hidePopover());\n', ""),
    "color_inherit": (COLS, "border-radius: 28px; transition: var(--glass-rise);",
                      "border-radius: 28px; transition: var(--glass-rise); color: inherit;"),
    "no_notice_room": (COLS, "max-height: calc(100dvh - var(--window-top, 70px) - var(--notice-room) - var(--queue-bottom));",
                       "max-height: calc(100dvh - var(--window-top, 70px) - var(--queue-bottom));"),
    "no_window_top_fallback": (COLS, "max-height: calc(100dvh - var(--window-top, 70px) - var(--notice-room)",
                               "max-height: calc(100dvh - var(--window-top) - var(--notice-room)"),
    "no_notice_height": (DESK, '  document.body.style.setProperty("--notice-height", `${sizes.reduce((sum, size) => sum + size, 0)}px`);\n', ""),
    "bars_give_room": (HCSS, "  height: calc(var(--tall) + var(--below));",
                       "  flex: 1 1 0; min-height: 0; max-height: calc(var(--tall) + var(--below));"),
    "small_hero_low": (HCSS, "@media (max-width: 999.98px) {\n  #hero .hero-normal",
                       "@media (max-width: 999.98px), (max-height: 639.98px) {\n  #hero .hero-normal"),
    "split_title": ("ui/src/pieces/hero/piece.js", "const name = splitTrack(track, mirror.state.library);",
                    "const name = splitTitle({ ...track, album_title: null, album_artist: null });"),
    "no_starting_style": (COLS, "@starting-style { .desk #queue:popover-open { opacity: 0; translate: 0 10px; scale: .98; } }\n", ""),
}

name = sys.argv[1]
path, old, new = PLANTS[name]
file = Path(path)
text = file.read_bytes().decode("utf-8")
found = text.count(old)
if found != 1:
    print(f"PLANT-MISS {name} {path} found {found}", flush=True)
    sys.exit(3)
file.write_bytes(text.replace(old, new).encode("utf-8"))
print(f"PLANT-ON {name} {path} {json.dumps(old)[:100]} -> {json.dumps(new)[:100]}", flush=True)
