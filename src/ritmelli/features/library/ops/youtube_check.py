from ritmelli.ports.http.effects import Get

PROBE = "https://www.youtube.com/generate_204"


def youtube_check() -> Get:
    return Get(PROBE, lane="library.youtube")
