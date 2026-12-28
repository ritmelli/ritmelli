def mic_ready(waiting: tuple[str, ...], mic: str) -> tuple[str, ...]:
    return tuple(name for name in waiting if name.lower() != mic.lower())
