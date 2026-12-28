def pending_setup(mic: str) -> tuple[str, str]:
    pending = "\0" + mic.lower()
    return pending, pending + "\0"
