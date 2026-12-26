"""Opens the app of the tree in PYTHONPATH with no change to its code, with the debugger port of WebView2 open."""

import sys

import webview

from ritmelli import app

webview.settings["REMOTE_DEBUGGING_PORT"] = 9333
sys.exit(app.main([]))
