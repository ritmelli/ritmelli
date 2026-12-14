from dataclasses import dataclass

from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class Post(Effect):
    url: str
    body: bytes


@dataclass(frozen=True)
class Posted(Event):
    of: Post
    status: int


@dataclass(frozen=True)
class PostFailed(Event):
    of: Post
    reason: str


@dataclass(frozen=True)
class Get(Effect):
    url: str


@dataclass(frozen=True)
class Got(Event):
    of: Get
    status: int


@dataclass(frozen=True)
class GetFailed(Event):
    of: Get
    reason: str
