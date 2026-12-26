"""Throwaway proof: plants the eight secrets in the state a real round left.
fault: in each text of the state, in fields the fault does not have, and in the notes.
count: the same with no fault, and as the names of versions whose setup failed.
where: in the fields of the fault that the journal does tell."""

import json
import sys
from pathlib import Path

SECRETS = [
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    "C:\\Users\\fulano\\Music\\Nome Secreto.m4a",
    "tok_segredo",
]
how, file = sys.argv[1], Path(sys.argv[2])
state, text = json.loads(file.read_bytes()), " ".join(SECRETS)
notes = {"data": text, "notas": SECRETS, "notas_en": SECRETS}
state["nova"] = {"versao": "0.900.5", **notes}
state["falhas"] = {"0.900.5": 1}
for name in ("erro", "log", "setup", "sha256", "versao", "instalada", "de", "outro"):
    state[name] = text
if how == "count":
    del state["fault"]
    state["falhas"] |= dict.fromkeys(SECRETS, 1)
else:
    fault = state["fault"]
    inside = fault["fault"]
    for each in (fault, inside, *inside["frames"]):
        each["texto"] = SECRETS
    inside["numbers"]["http"] = 404
    if how == "where":
        fault["where"], inside["type"] = "busca secreta", "Nome Secreto"
        inside["frames"][-1]["file"] = SECRETS[6]
file.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
