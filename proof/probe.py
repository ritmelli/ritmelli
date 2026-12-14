import asyncio
import base64
import functools
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from subprocess import PIPE

import aiohttp

HERE = Path(__file__).resolve().parent
TOOLS = Path(os.environ.get("SHOT_TOOLS", HERE.parent / "tools"))
sys.path.insert(0, str(TOOLS))
import shot  # noqa: E402

SEEDS = Path(os.environ.get("SEEDS", HERE / "seeds"))
OUT = Path(os.environ.get("OUT", "/tmp"))


def say(*words):
    print(*words, flush=True)


class Probe(shot.Tab):
    def __init__(self, *args):
        super().__init__(*args)
        self.events = []

    async def call(self, method, args, seconds=shot.READY):
        sent = {"id": next(self.ids), "method": method, "params": args, **self.session}
        await self.socket.send_json(sent)
        async with asyncio.timeout(seconds):
            while (reply := await self.socket.receive_json()).get("id") != sent["id"]:
                if reply.get("method") == "Network.requestWillBeSent":
                    self.events.append(reply["params"]["request"])
        return reply.get("result", {})

    def posts(self, name):
        return sum(1 for r in self.events if r.get("method") == "POST" and r.get("url", "").endswith(f"/api/command/{name}"))


async def page(ws, size, *, seed=None, url=None, role="pc", media=None, lang=None, network=False):
    mock = None
    ports = {}
    if seed is not None:
        mock = subprocess.Popen([*shot.MOCK, str(seed)], stdin=PIPE, stdout=PIPE)
        ports = json.loads(mock.stdout.readline())
        url = ports[role] + shot.PAGE
    tab = Probe(ws, ports, mock)
    tab.context = await tab.call("Target.createBrowserContext", {"disposeOnDetach": True})
    target = await tab.call("Target.createTarget", {"url": "about:blank", **tab.context})
    attached = await tab.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})
    tab.session = {"sessionId": attached["sessionId"]}
    width, height = size
    await tab.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, **shot.SCREEN})
    if media:
        await tab.call("Emulation.setEmulatedMedia", {"features": [{"name": media[0], "value": media[1]}]})
    if lang == "pt":
        agent = await tab.value("navigator.userAgent")
        await tab.call("Emulation.setUserAgentOverride", {"userAgent": agent, "acceptLanguage": "pt-BR"})
        await tab.call("Emulation.setLocaleOverride", {"locale": "pt-BR"})
    if network:
        await tab.call("Network.enable", {})
    await tab.call("Page.enable", {})
    await tab.call("Page.navigate", {"url": url})
    if seed is not None:
        ready = await tab.until(shot.READY, shot.called(shot.LOADED))
        say("  ready", ready, "lang", await tab.value("document.documentElement.lang"))
    return tab


async def close(tab):
    tab.session = {}
    await tab.call("Target.disposeBrowserContext", tab.context)
    if tab.mock is not None:
        tab.mock.stdin.close()
        try:
            tab.mock.wait(10)
        except subprocess.TimeoutExpired:
            tab.mock.kill()


async def state_of(tab):
    async with aiohttp.ClientSession() as client, client.get(tab.ports["pc"] + "/api/events") as reply:
        kind, lines = None, []
        async for raw in reply.content:
            line = raw.decode().rstrip("\r\n")
            if line.startswith("event:"):
                kind = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                lines.append(line[5:].removeprefix(" "))
            elif line == "":
                if kind == "state":
                    return json.loads("\n".join(lines))["state"]
                kind, lines = None, []
    return None


async def seen(tab, selector, text, seconds=shot.EXPECT):
    return await tab.until(seconds, shot.called(shot.SEEN, selector, text))


async def wait(tab, ms):
    await tab.value(shot.WAIT.format(int(ms)))


async def must_click(tab, selector):
    ok = await tab.click(selector)
    say("  click", selector, ok)
    return ok


def check(label, ok, detail=""):
    say("CHECK", "PASS" if ok else "FAIL", label, detail)
    return ok


def summary(name, oks):
    say("RESULT", name, "PASS" if all(oks) else "FAIL")


def items_of(state):
    return [(e["title"], e.get("similar", False)) for e in state["queue"]["items"]]


async def item3(ws):
    oks = []
    for size in ((1366, 768), (720, 540)):
        tab = await page(ws, size, seed=SEEDS / "fila.json")
        await must_click(tab, "#dock .queue")
        await tab.until(3, "document.querySelector('#queue').matches(':popover-open')")
        await must_click(tab, "#queue .clear")
        await seen(tab, "#queue dialog", "Clear the tracks you chose?")
        await must_click(tab, "#queue dialog [value=yes]")
        notice = await seen(tab, "#notice", "Cleared the tracks you chose.")
        state = await state_of(tab)
        items = items_of(state)
        oks.append(check(f"item3 {size[0]}x{size[1]} notice", notice))
        oks.append(check(f"item3 {size[0]}x{size[1]} queue.items", items == [("Nine", True)], json.dumps(items)))
        await close(tab)
    summary("item3", oks)


async def item4(ws):
    tab = await page(ws, (1366, 768), seed=SEEDS / "fila.json")
    before = (await state_of(tab))["queue"]["shuffle"]
    await must_click(tab, "#dock .queue")
    await tab.until(3, "document.querySelector('#queue').matches(':popover-open')")
    await must_click(tab, "#queue .shuffle")
    await tab.until(3, "document.querySelector('#queue .shuffle').getAttribute('aria-pressed') === 'true'")
    after = (await state_of(tab))["queue"]["shuffle"]
    summary("item4", [check("item4 queue.shuffle", before is False and after is True, f"before {before} after {after}")])
    await close(tab)


async def item5(ws, tag):
    tab = await page(ws, (1366, 768), seed=SEEDS / "fila.json")
    reads = []
    for _ in range(2):
        await tab.pressed("Space")
        await wait(tab, 700)
        reads.append((await state_of(tab))["playback"]["status"])
    summary("item5-" + tag, [check("item5 Space twice playback.status", reads == ["paused", "playing"], json.dumps(reads))])
    await close(tab)


READ_SAVE = """(() => {
  const row = [...document.querySelectorAll('#queue li[data-qid]')].find((li) => li.textContent.includes('Nine'));
  const save = row?.querySelector('.save');
  if (!save) return null;
  const name = save.querySelector('.kept .name');
  const box = save.getBoundingClientRect();
  return { disabled: save.getAttribute('aria-disabled'), label: save.getAttribute('aria-label'),
           kept: name?.textContent ?? null, keptShown: name ? name.checkVisibility({ visibilityProperty: true }) : null,
           saveShown: save.checkVisibility({ visibilityProperty: true }), cursor: getComputedStyle(save).cursor,
           x: box.x + box.width / 2, y: box.y + box.height / 2, w: box.width, h: box.height,
           top: (() => { const at = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
                         return save.contains(at); })(),
           at: (() => { const at = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
                        return at ? (at.closest('[id]')?.id ?? '') + ' ' + at.localName + '.' + String(at.className?.baseVal ?? at.className) : null; })(),
           dock: document.body.style.getPropertyValue('--dock-height'),
           windowTop: document.documentElement.style.getPropertyValue('--window-top') };
})()"""
HITS = """(() => {
  window.__hits = [];
  for (const kind of ['pointerdown', 'click']) {
    document.addEventListener(kind, (e) => {
      const t = e.target;
      window.__hits.push(kind + ':' + (t.closest('#queue .save') ? 'queue-save' : (t.closest('[id]')?.id ?? '') + ' ' + t.localName));
    }, true);
  }
  return true;
})()"""


async def steady(tab):
    last = None
    for _ in range(24):
        read = await tab.value(READ_SAVE)
        if read and last and read["top"] and abs(read["x"] - last["x"]) < 0.5 and abs(read["y"] - last["y"]) < 0.5:
            return read
        last = read
        await wait(tab, 250)
    return last


def kept(state):
    return json.dumps({"shelf": state["library"]["shelf"], "items": state["queue"]["items"]}, sort_keys=True)


async def item6(ws, tag, screens=("desk", "phone")):
    oks = []
    for screen in screens:
        phone = screen == "phone"
        size = (390, 844) if phone else (1366, 768)
        tab = await page(ws, size, seed=SEEDS / "salva.json", role="phone" if phone else "pc", lang="pt",
                         network=True)
        if phone:
            await tab.touched()
            await must_click(tab, "#buttons [data-pane=queue]")
        else:
            await must_click(tab, "#dock .queue")
        await tab.until(3, "Boolean(document.querySelector('#queue li[data-qid] .save'))")
        if not phone:
            await tab.until(5, "document.body.style.getPropertyValue('--dock-height') !== '' && document.documentElement.style.getPropertyValue('--window-top') !== ''")
        await wait(tab, 400)
        read = await steady(tab)
        say(f"  item6 {screen} read", json.dumps(read, ensure_ascii=False))
        oks.append(check(f"item6 {screen} save key on top at its centre", bool(read) and read["top"], str(read and read["at"])))
        await tab.value(HITS)
        before = await state_of(tab)
        oks.append(check(f"item6 {screen} aria-disabled", bool(read) and read["disabled"] == "true",
                         str(read and read["disabled"])))
        oks.append(check(f"item6 {screen} label", bool(read) and read["label"] == "Na prateleira: Nine",
                         str(read and read["label"])))
        oks.append(check(f"item6 {screen} Salva shown", bool(read) and read["kept"] == "Salva" and read["keptShown"] is True,
                         f"{read and read['kept']} shown {read and read['keptShown']}"))
        if read:
            tab.events.clear()
            if phone:
                await tab.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": read["x"], "y": read["y"]}]})
                await tab.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            else:
                for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                    await tab.call("Input.dispatchMouseEvent", {"type": kind, "x": read["x"], "y": read["y"], **shot.MOUSE})
            await wait(tab, 1000)
            hits = await tab.value("window.__hits")
            oks.append(check(f"item6 {screen} the press reached the save key", bool(hits) and all(h.endswith("queue-save") for h in hits),
                             json.dumps(hits)))
            after = await state_of(tab)
            counts = {name: tab.posts(name) for name in ("delete", "save", "move")}
            all_posts = [r["url"].rsplit("/", 1)[-1] for r in tab.events if r.get("method") == "POST"]
            oks.append(check(f"item6 {screen} press sends none", counts == {"delete": 0, "save": 0, "move": 0},
                             f"{json.dumps(counts)} posts {all_posts}"))
            oks.append(check(f"item6 {screen} shelf and queue as before", kept(before) == kept(after),
                             f"shelf {[r['title'] for r in after['library']['shelf']]} queue {items_of(after)}"))
        await close(tab)
    summary("item6-" + tag, oks)


CONTROLS = """(() => {
  const sel = 'button, input, select, textarea, a[href], [role=switch], [role=button], [tabindex]:not([tabindex="-1"])';
  const out = [];
  const roots = [['top', document.querySelector('.desk > .top')], ['queue', document.querySelector('#queue')]];
  for (const [where, root] of roots) {
    for (const each of root.querySelectorAll(sel)) {
      if (!each.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
      const box = each.getBoundingClientRect();
      if (box.width < 1 || box.height < 1) continue;
      const x = box.x + box.width / 2, y = box.y + box.height / 2;
      const scroller = each.closest('#queue > ol');
      if (scroller) {
        const clip = scroller.getBoundingClientRect();
        if (y < clip.top || y > clip.bottom) continue;
      }
      if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) { out.push({ where, name: each.className || each.localName, out: true }); continue; }
      const at = document.elementFromPoint(x, y);
      out.push({ where, name: (each.className || each.localName).toString().slice(0, 30), label: (each.getAttribute('aria-label') || each.textContent || '').trim().slice(0, 30),
                 ok: each.contains(at), at: at ? (at.id || at.className || at.localName).toString().slice(0, 30) : null });
    }
  }
  const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right, h: b.height }; };
  const notice = document.querySelector('#notice');
  const list = document.querySelector('#queue > ol');
  return { controls: out, notice: r(notice), noticeShown: notice && !notice.hidden && notice.matches(':popover-open'),
           noticeText: notice?.textContent, top: r(document.querySelector('.desk > .top')), queue: r(document.querySelector('#queue')),
           queueOpen: document.querySelector('#queue').matches(':popover-open'),
           scroll: list ? [list.scrollHeight, list.clientHeight] : null,
           noticeHeight: getComputedStyle(document.body).getPropertyValue('--notice-height'),
           pill: (() => { const p = document.querySelector('#search .pill'); const b = p.getBoundingClientRect();
                          return p.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)); })() };
})()"""


def crosses(a, b):
    return a and b and a["top"] < b["bottom"] and b["top"] < a["bottom"] and a["left"] < b["right"] and b["left"] < a["right"]


async def item9(ws, tag):
    oks = []
    for size in ((1366, 768), (720, 540)):
        label = f"{size[0]}x{size[1]}"
        tab = await page(ws, size, seed=SEEDS / "cheia.json")
        await must_click(tab, "#hero .save")
        shown = await seen(tab, "#notice", "Removed from the shelf")
        await must_click(tab, "#dock .queue")
        await tab.until(3, "document.querySelector('#queue').matches(':popover-open')")
        await wait(tab, 500)
        read = await tab.value(CONTROLS)
        say(f"  item9 {label}", json.dumps({k: v for k, v in read.items() if k != "controls"}, ensure_ascii=False))
        bad = [c for c in read["controls"] if not c.get("ok")]
        say(f"  item9 {label} controls", len(read["controls"]), "covered", json.dumps(bad, ensure_ascii=False))
        oks.append(check(f"item9 {label} notice shows", shown and bool(read["noticeShown"]), str(read["noticeText"])))
        oks.append(check(f"item9 {label} notice off the top", not crosses(read["notice"], read["top"]),
                         f"notice {read['notice']} top {read['top']}"))
        oks.append(check(f"item9 {label} notice off the queue", not crosses(read["notice"], read["queue"]),
                         f"queue {read['queue']}"))
        oks.append(check(f"item9 {label} no control covered", not bad and read["pill"], f"{len(read['controls'])} controls, pill {read['pill']}"))
        oks.append(check(f"item9 {label} list scrolls", bool(read["scroll"]) and read["scroll"][0] > read["scroll"][1], str(read["scroll"])))
        nh = read["notice"]["h"] if read["notice"] else None
        oks.append(check(f"item9 {label} --notice-height", read["noticeHeight"].strip() == "46px" and nh is not None and abs(nh - 46) < 0.5,
                         f"var {read['noticeHeight']!r} notice {nh}"))
        await close(tab)
    summary("item9-" + tag, oks)


TOP_VAR = "document.documentElement.style.getPropertyValue('--window-top')"
TOP_READ = """(() => {
  const q = document.querySelector('#queue');
  const b = q.getBoundingClientRect();
  const top = document.querySelector('.desk > .top').getBoundingClientRect();
  const list = q.querySelector(':scope > ol');
  return { top: b.top, bottom: b.bottom, left: b.left, right: b.right, h: b.height, deskTop: top.bottom,
           innerWidth, innerHeight, open: q.matches(':popover-open'), maxHeight: getComputedStyle(q).maxHeight,
           windowTop: document.documentElement.style.getPropertyValue('--window-top'),
           scroll: list ? [list.scrollHeight, list.clientHeight] : null };
})()"""


async def item9top(ws, tag):
    oks = []
    for name in ("cheia", "fila"):
        for size in ((1366, 768), (720, 540)):
            label = f"{name} {size[0]}x{size[1]}"
            tab = await page(ws, size, seed=SEEDS / f"{name}.json")
            written = await tab.until(5, f"{TOP_VAR} !== ''")
            before = await tab.value(TOP_VAR)
            await tab.value("document.documentElement.style.removeProperty('--window-top')")
            gone = await tab.value(TOP_VAR)
            await must_click(tab, "#dock .queue")
            await tab.until(3, "document.querySelector('#queue').matches(':popover-open')")
            await wait(tab, 600)
            read = await tab.value(TOP_READ)
            fits = await tab.value(shot.called(shot.FITS))
            say(f"  item9top {label} written {written} before {before!r} removed {gone!r}", json.dumps(read), json.dumps(fits))
            inside = (read["top"] >= -1 and read["left"] >= -1 and read["bottom"] <= read["innerHeight"] + 1
                      and read["right"] <= read["innerWidth"] + 1)
            under = read["top"] >= read["deskTop"] - 0.5
            ok = read["open"] and written and gone == "" and read["windowTop"] == "" and inside and under
            oks.append(check(f"item9top {label} queue inside the window and under the top, with --window-top removed", ok,
                             f"queue {read['top']:.1f} to {read['bottom']:.1f} of {read['innerHeight']}, top ends {read['deskTop']:.1f}, "
                             f"max-height {read['maxHeight']}, --window-top now {read['windowTop']!r}, fits.top {fits['top']!r}"))
            await close(tab)
    summary("item9top-" + tag, oks)


FRAMES = """(async () => {
  const q = document.querySelector('#queue');
  const out = [];
  const start = performance.now();
  for (let i = 0; i < 40; i++) {
    const b = q.getBoundingClientRect();
    out.push([Math.round(performance.now() - start), Math.round(b.top), Math.round(b.bottom), getComputedStyle(q).maxHeight,
              document.documentElement.style.getPropertyValue('--window-top'), document.body.style.getPropertyValue('--dock-height'),
              document.body.style.getPropertyValue('--notice-height')]);
    await new Promise((done) => requestAnimationFrame(() => done()));
  }
  return out;
})()"""
SINCE = "Math.round(performance.now())"
VARS = "[document.documentElement.style.getPropertyValue('--window-top'), document.body.style.getPropertyValue('--dock-height'), Math.round(performance.now())]"


async def item9diag(ws, tag, sizes=("720x540", "1366x768")):
    for size in sizes:
        w, h = map(int, size.split("x"))
        tab = await page(ws, (w, h), seed=SEEDS / "cheia.json")
        say(f"  diag {size} vars at ready", json.dumps(await tab.value(VARS)))
        await tab.click("#hero .save")
        await seen(tab, "#notice", "Removed from the shelf")
        say(f"  diag {size} vars before the queue", json.dumps(await tab.value(VARS)))
        await tab.click("#dock .queue")
        fits = await tab.value(shot.called(shot.FITS))
        frames = await tab.value(FRAMES)
        say(f"  diag {size} fits right after the click", json.dumps(fits))
        say(f"  diag {size} frames [ms, top, bottom, max-height, --window-top, --dock-height, --notice-height]")
        for frame in frames[:6] + frames[-2:]:
            say("   ", json.dumps(frame))
        await close(tab)


INTER = """(() => {
  const style = document.createElement("style");
  style.textContent = `
    @font-face { font-family: "Inter"; font-weight: 100 900; src: url(/fonts/Inter-latin.woff2) format("woff2"); unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD; }
    @font-face { font-family: "Inter"; font-weight: 100 900; src: url(/fonts/Inter-latin-ext.woff2) format("woff2"); unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF; }`;
  document.head.append(style);
  return document.fonts.load('400 18px "Inter"').then(() => document.fonts.ready).then(() => document.fonts.check('400 18px "Inter"'));
})()"""
BOXES = """(pairs) => {
  const out = {};
  for (const [name, selector] of Object.entries(pairs)) {
    const element = document.querySelector(selector);
    if (!element) { out[name] = null; continue; }
    const box = element.getBoundingClientRect();
    out[name] = { x: box.x, y: box.y, w: box.width, h: box.height, right: box.right, bottom: box.bottom };
  }
  return out;
}"""


def serve(folder):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


async def crop(tab, name, box):
    clip = {"x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"], "scale": 1}
    data = base64.b64decode((await tab.call("Page.captureScreenshot", {"format": "png", "clip": clip}))["data"])
    (OUT / f"{name}.png").write_bytes(data)
    say("SHA256", name, hashlib.sha256(data).hexdigest(), len(data))


def near(label, app, proto, app_frame, proto_frame, oks, edges=True):
    if not app or not proto:
        oks.append(check(label, False, f"missing app {app} proto {proto}"))
        return
    rw, rh = app["w"] / proto["w"] - 1, app["h"] / proto["h"] - 1
    detail = f"app {app['w']:.1f}x{app['h']:.1f} proto {proto['w']:.1f}x{proto['h']:.1f} dw {rw * 100:+.1f}% dh {rh * 100:+.1f}%"
    ok = abs(rw) <= 0.12 and abs(rh) <= 0.12
    if edges:
        ar, ab = app_frame["right"] - app["right"], app_frame["bottom"] - app["bottom"]
        pr, pb = proto_frame["right"] - proto["right"], proto_frame["bottom"] - proto["bottom"]
        detail += f" right gap app {ar:.1f} proto {pr:.1f} bottom gap app {ab:.1f} proto {pb:.1f}"
        ok = ok and abs(ar - pr) <= 24 and abs(ab - pb) <= 24
    oks.append(check(label, ok, detail))


async def proto_page(ws, query, size):
    server = serve(HERE / "proto")
    url = f"http://127.0.0.1:{server.server_address[1]}/prototype/index.html{query}"
    tab = await page(ws, size, url=url)
    await tab.until(10, "Boolean(document.querySelector('#app-shell'))")
    say("  proto inter", await tab.value(INTER))
    await wait(tab, 1500)
    return tab, server


async def item10_12(ws, tag):
    oks10, oks12 = [], []
    for label, proto_size, query, app_size in (
        ("wide", (1400, 900), "?overlay=queue", (1320, 790)),
        ("compact", (1000, 960), "?mode=compact&overlay=queue", (740, 838)),
    ):
        proto, server = await proto_page(ws, query, proto_size)
        p = await proto.value(shot.called(BOXES, {"frame": "#app-shell", "queue": ".queue-popover", "hero": "#hero-container",
                                                  "bars": ".waveform-bars"}))
        say(f"  item10 {label} proto", json.dumps(p))
        await crop(proto, f"item10-{tag}-proto-{label}", p["queue"])
        await crop(proto, f"item12-{tag}-proto-{label}", p["hero"])
        await close(proto)
        server.shutdown()
        app = await page(ws, app_size, seed=SEEDS / "proto.json", lang="pt")
        await must_click(app, "#dock .queue")
        await app.until(3, "document.querySelector('#queue').matches(':popover-open')")
        await wait(app, 900)
        a = await app.value(shot.called(BOXES, {"queue": "#queue", "hero": "#hero", "waves": "#hero .waves"}))
        a["frame"] = {"x": 0, "y": 0, "w": app_size[0], "h": app_size[1], "right": app_size[0], "bottom": app_size[1]}
        extra = await app.value("""(() => {
          const layer = document.querySelector('#queue > .refraction');
          const waves = document.querySelector('#hero .waves');
          return { refraction: Boolean(layer), filter: layer ? getComputedStyle(layer).backdropFilter : null,
                   below: waves ? getComputedStyle(waves).getPropertyValue('--below') : null,
                   rows: document.querySelectorAll('#queue li[data-qid]').length, lang: document.documentElement.lang };
        })()""")
        say(f"  item10 {label} app", json.dumps(a), json.dumps(extra))
        await crop(app, f"item10-{tag}-app-{label}", a["queue"])
        await crop(app, f"item12-{tag}-app-{label}", a["hero"])
        await close(app)
        near(f"item10 {label} #queue vs .queue-popover", a["queue"], p["queue"], a["frame"], p["frame"], oks10)
        oks10.append(check(f"item10 {label} refraction", extra["refraction"] and str(extra["filter"]).startswith("url("),
                           str(extra["filter"])[:60]))
        near(f"item12 {label} #hero vs #hero-container height", {**a["hero"], "w": p["hero"]["w"]}, p["hero"], None, None,
             oks12, edges=False)
        below = float(str(extra["below"]).strip().removesuffix("px") or 0)
        waves = dict(a["waves"]) if a["waves"] else None
        if waves:
            waves["h"] -= below
        near(f"item12 {label} .waves less {below}px vs .waveform-bars", waves, p["bars"], None, None, oks12, edges=False)
    summary("item10-" + tag, oks10)
    summary("item12-" + tag, oks12)


DOCK = "(() => { const b = document.querySelector('#dock .buttons').getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height, bottom: b.bottom, right: b.right }; })()"


async def item11(ws, tag):
    oks = []
    for size in ((1280, 640), (999, 540), (720, 540)):
        boxes = {}
        for name in ("fila", "crossing"):
            tab = await page(ws, size, seed=SEEDS / f"{name}.json")
            await wait(tab, 900)
            boxes[name] = await tab.value(DOCK)
            live = await tab.value("Boolean(document.querySelector('#hero[data-live]'))")
            say(f"  item11 {size[0]}x{size[1]} {name} live {live}", json.dumps(boxes[name]))
            await close(tab)
        f, c = boxes["fila"], boxes["crossing"]
        same = all(abs(f[k] - c[k]) <= 1 for k in ("x", "y", "w", "h"))
        inside = all(b["bottom"] <= size[1] and b["right"] <= size[0] and b["x"] >= 0 and b["y"] >= 0 for b in (f, c))
        oks.append(check(f"item11 {size[0]}x{size[1]}", same and inside, f"fila {f} crossing {c}"))
    summary("item11-" + tag, oks)


RISE = """(async () => {
  const q = document.querySelector('#queue');
  const read = () => { const s = getComputedStyle(q); return { opacity: s.opacity, translate: s.translate, scale: s.scale, t: Math.round(performance.now() - start) }; };
  const start = performance.now();
  await new Promise((done) => requestAnimationFrame(() => done()));
  const reads = [read()];
  for (let i = 0; i < 8; i++) { await new Promise((done) => setTimeout(done, 60)); reads.push(read()); }
  return reads;
})()"""


async def item15(ws, tag):
    oks = []
    for media in (None, ("prefers-reduced-motion", "reduce")):
        name = "reduced" if media else "normal"
        tab = await page(ws, (1366, 768), seed=SEEDS / "fila.json", media=media)
        await wait(tab, 300)
        point = await tab.value(shot.called(shot.CENTER, "#dock .queue"))
        for kind in ("mousePressed", "mouseReleased"):
            await tab.call("Input.dispatchMouseEvent", {"type": kind, "x": point[0], "y": point[1], **shot.MOUSE})
        reads = await tab.value(RISE)
        say(f"  item15 {name}", json.dumps(reads))
        first, last = reads[0], reads[-1]
        if media:
            ok = all(r["translate"] == "none" and r["scale"] == "none" for r in reads) and float(first["opacity"]) < 1 and last["opacity"] == "1"
        else:
            ok = (float(first["opacity"]) < 1 and first["translate"] != "none" and first["scale"] != "none"
                  and last["opacity"] == "1" and last["translate"] == "none" and last["scale"] == "none")
        oks.append(check(f"item15 {name}", ok, f"first {first} last {last}"))
        await close(tab)
    summary("item15-" + tag, oks)


async def main():
    item, tag = sys.argv[1], sys.argv[2]
    with shot.opened() as address:
        async with aiohttp.ClientSession() as session:
            ws = await session.ws_connect(address, max_msg_size=0)
            if item == "item3":
                await item3(ws)
            elif item == "item4":
                await item4(ws)
            elif item == "item5":
                await item5(ws, tag)
            elif item == "item6":
                await item6(ws, tag, tuple(sys.argv[3:]) or ("desk", "phone"))
            elif item == "item9":
                await item9(ws, tag)
            elif item == "item9top":
                await item9top(ws, tag)
            elif item == "item9diag":
                await item9diag(ws, tag, tuple(sys.argv[3:]) or ("720x540", "1366x768"))
            elif item == "item10":
                await item10_12(ws, tag)
            elif item == "item11":
                await item11(ws, tag)
            elif item == "item15":
                await item15(ws, tag)
            await ws.close()


if __name__ == "__main__":
    asyncio.run(main())
