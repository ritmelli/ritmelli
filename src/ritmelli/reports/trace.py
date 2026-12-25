"""What of the stack of an error may leave the PC. A line of ours goes when the code of
the app has it, and a line of a library when the exe carries the library. The rest goes
as `other`: a title or a folder of the person can look like the name of a function."""

import re
import sys
from collections.abc import Sequence
from functools import cache
from importlib.util import find_spec
from operator import ne
from types import CodeType
from typing import Any, NamedTuple

type Fields = dict[str, Any]

OTHER = "other"
MOST_STACKS = 8
PAGE_FILE = re.compile(r"(?:\w+/)*[\w-]+\.(?:js|css)")
LIBRARIES = sys.stdlib_module_names | frozenset(
    (
        "aiohappyeyeballs aiohttp aiosignal attr attrs bottle brotli certifi cffi"
        " charset_normalizer clr clr_loader comtypes Cryptodome frozenlist idna"
        " multidict mutagen numpy onnxruntime packaging pedalboard propcache"
        " proxy_tools pycparser pythonnet requests scipy segno sounddevice"
        " typing_extensions urllib3 websockets webview yarl yt_dlp yt_dlp_ejs"
        " ytmusicapi"
    ).split()
)
TYPES_OF_A_CHILD = frozenset(
    (
        "NativeCrash NotOnTheCard Refused DownloadError ExtractorError"
        " GeoRestrictedError RegexNotFoundError TransportError UnavailableVideoError"
        " UnsupportedError YTMusicServerError YTMusicUserError ChunkedEncodingError"
        " ConnectTimeout ConnectTimeoutError MaxRetryError NameResolutionError"
        " NewConnectionError ProtocolError ProxyError ReadTimeout ReadTimeoutError"
    ).split()
)


@cache
def _places(module: str, /) -> set[tuple[str, int | None]]:
    """Each function of a module with each of its lines. It reads the code of the module
    and does not run it."""
    try:
        spec = find_spec(module)
    except ImportError:
        return set()
    loader: Any = spec and spec.loader
    codes: list[CodeType] = [loader.get_code(module)] if loader else []
    for code in codes:
        codes += [each for each in code.co_consts if isinstance(each, CodeType)]
    return {(code.co_name, line) for code in codes for *_, line in code.co_lines()}


def _checked(frame: Fields, page: bool, same_build: bool, /) -> tuple[str, ...]:
    """The names of the fields of a frame that go, none for a frame that stays. The
    function of a library goes only when the app already has the module loaded: loading
    one such as yt_dlp just to look would hold the interpreter."""
    file, function = frame["file"], frame["function"]
    whole = ("file", "function", "line")
    unnamed = ("file", "line")
    named = function.strip("<>").isidentifier()
    if page:
        return (whole if named else unnamed) if PAGE_FILE.fullmatch(file) else ()
    parts = file.removesuffix(".py").split("/")
    if not file.endswith(".py") or not all(map(str.isidentifier, parts)):
        return ()
    module = ".".join(parts).removesuffix(".__init__")
    place = function, frame["line"]
    if frame["ours"]:
        known = place in _places(f"ritmelli.{module}") if same_build else named
        return whole if known else ()
    if parts[0] not in LIBRARIES:
        return ()
    return whole if module in sys.modules and place in _places(module) else unnamed


def _frame(given: Fields, page: bool, same_build: bool, /) -> Fields:
    names = _checked(given, page, same_build)
    if not names or not isinstance(given["line"], int):
        return {"file": OTHER, "ours": False}
    return {name: given[name] for name in names} | {"ours": bool(given["ours"])}


def _stack(
    given: Sequence[Fields], page: bool, same_build: bool, /
) -> tuple[list[Fields], int]:
    """The frames that go, and how many of them are not as given."""
    kept = [_frame(each, page, same_build) for each in given]
    return kept, sum(map(ne, given, kept))


def _raised(kind: type[BaseException], name: str, /) -> bool:
    below = kind.__subclasses__()
    return kind.__name__ == name or any(_raised(each, name) for each in below)


def _link(given: Fields, page: bool, same_build: bool, /) -> "Trace":
    kind = given["type"]
    if page:
        known = kind.isalpha() and kind[0].isupper()
    else:
        known = kind in TYPES_OF_A_CHILD or _raised(BaseException, kind)
    frames, changed = _stack(given["frames"], page, same_build)
    fields = {"type": kind if known else OTHER, "frames": frames}
    return Trace(fields, changed + (not known))


class Trace(NamedTuple):
    """left_out counts the types and the frames that do not go as given, and the threads
    that stay. same_build is False for what another build recorded: the code of now
    does not have its lines, so a line of ours is checked by its form."""

    fields: Fields
    left_out: int

    @classmethod
    def of(cls, fault: Fields, process: str, same_build: bool, /) -> "Trace":
        """The stack of the page comes in already checked against `ui/src`, so here it
        is checked by its form."""
        given = (fault, *fault["causes"])
        links = [_link(each, process == "screen", same_build) for each in given]
        first, *causes = [each.fields for each in links]
        return cls(first | {"causes": causes}, sum(each.left_out for each in links))

    @classmethod
    def of_stall(cls, threads: Sequence[Fields], same_build: bool, /) -> "Trace":
        """The stack of the thread that got stuck. With none marked, the stacks with a
        line of ours: one of them holds the interpreter. No thread gives its name."""
        stuck = [each for each in threads if each.get("stuck")]
        chosen = stuck or threads
        stacks = [_stack(each["frames"], False, same_build) for each in chosen]
        if not stuck:
            stacks = [s for s in stacks if any(frame["ours"] for frame in s[0])]
        going = stacks[:MOST_STACKS]
        left_out = len(threads) - len(going) + sum(changed for _, changed in going)
        return cls({"stacks": [kept for kept, _ in going]}, left_out)
