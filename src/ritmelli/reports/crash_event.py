"""Where a native crash was, and how its event tells it to Sentry. With the debug id of
the module, Sentry finds the function and the line in the .pdb of that build."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import PurePath


@dataclass(frozen=True)
class Module:
    """One that is not public has only a name, `other`."""

    name: str
    version: str | None = None
    debug_id: str | None = None

    def place(self, numbers: Mapping[str, float] | None, /) -> list[str]:
        """The module, its version and the address in it, without what is not known."""
        match numbers:
            case {"offset": offset}:
                address = hex(int(offset))
            case _:
                address = None
        parts = (self.name, self.version, address)
        return [each for each in parts if each is not None]

    def shown(self) -> "Module":
        """As a context tells it, with a `v` before the version: Sentry replaces a text
        that looks like an IP address in a context, and `1.2.0.0` does."""
        return replace(self, version=self.version and f"v{self.version}")

    def interfaces(self, numbers: Mapping[str, float] | None, /) -> dict[str, object]:
        """One line of text when Sentry has too little to look the address up. Else the
        address, from the start of the module, with no fingerprint: Sentry groups by the
        function it finds."""
        match numbers:
            case {"exception": code, "offset": offset, "size": size} if self.debug_id:
                frame = {
                    "instruction_addr": hex(int(offset)),
                    "addr_mode": "rel:0",
                    "package": self.name,
                }
                trace = {"instruction_addr_adjustment": "none", "frames": [frame]}
                raised = {"type": f"0x{int(code):08X}", "stacktrace": trace}
                image = {
                    "type": "pe",
                    "image_addr": "0x0",
                    "image_size": size,
                    "code_file": self.name,
                    "debug_file": str(PurePath(self.name).with_suffix(".pdb")),
                    "debug_id": self.debug_id,
                }
                return {
                    "platform": "native",
                    "level": "fatal",
                    "exception": {"values": [raised]},
                    "debug_meta": {"images": [image]},
                }
            case _:
                place = self.place(numbers)
                text = " ".join(("crash", *place))
                return {"logentry": {"formatted": text}, "fingerprint": place}
