"""Opens the app of the tree in PYTHONPATH with no change to its code, and writes in run.err when pywebview hears that WebView2 started or failed, and when the window takes off its title bar, which is when it asks to hear the same."""

import sys
import time

import webview

from ritmelli import app
from ritmelli.ports.window import run


def said(what: str) -> None:
    print(f"proof: {time.perf_counter() * 1000:.1f} ms, {what}", file=sys.stderr)


def watched() -> None:
    from webview.platforms import edgechromium

    chrome = edgechromium.EdgeChrome
    ready, made, going, came = chrome.on_webview_ready, chrome.__init__, chrome.on_navigation_start, chrome.on_navigation_completed

    def heard(self, sender, args):
        said(f"pywebview hears that WebView2 {'started' if args.IsSuccess else 'failed'}")
        ready(self, sender, args)

    def making(self, *given):
        said("pywebview makes the page")
        made(self, *given)
        said("the page is made")

    def goes(self, sender, args):
        said("the page starts to load")
        going(self, sender, args)

    def comes(self, sender, args):
        said("the page loaded")
        came(self, sender, args)

    chrome.on_webview_ready, chrome.__init__, chrome.on_navigation_start, chrome.on_navigation_completed = heard, making, goes, comes


taken, start = run.take_off_title_bar, run.webview.start


def takes(*given):
    said("before_show of the app runs, after it asked for the start event")
    return taken(*given)


def starts(**given):
    """A mark goes right before the before_show of show, which ends with the second call in the head, and one right after."""
    watched()
    each = webview.windows[0].events.before_show._items
    [at] = [n for n, one in enumerate(each) if one.__qualname__ == "show.<locals>.before_show"]
    each.insert(at + 1, lambda: said("the before_show of show ended"))
    each.insert(at, lambda: said("the before_show of show starts"))
    start(**given)


run.take_off_title_bar, run.webview.start = takes, starts
sys.exit(app.main([]))
