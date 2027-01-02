PENDING = "\0"


def pending_setup(mic: str) -> tuple[str, str]:
    pending = PENDING + mic.lower()
    return pending, pending + PENDING
