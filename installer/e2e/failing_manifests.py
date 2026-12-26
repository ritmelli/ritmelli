"""Throwaway proof: signed manifests for the update task of a test PC, one for each
<version>=<file> given. An empty file is a setup that the server does not have. Prints
the public key, in base64."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from Cryptodome.PublicKey import ECC
from Cryptodome.Signature import eddsa

url, folder = sys.argv[1], Path(sys.argv[2])
key = ECC.generate(curve="Ed25519")
signer = eddsa.new(key, "rfc8032")
for version, _, file in (each.partition("=") for each in sys.argv[3:]):
    data = Path(file).read_bytes() if file else b"missing"
    out, setup = folder / f"v{version}", f"Ritmelli-{version}-setup.exe"
    out.mkdir(parents=True, exist_ok=True)
    if file:
        (out / setup).write_bytes(data)
    installer = {
        "url": f"{url}/v{version}/{setup}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "tamanho": len(data),
    }
    told = {"formato": 1, "app": "ritmelli", "versao": version, "instalador": installer}
    manifest = json.dumps(told).encode()
    signature = base64.b64encode(signer.sign(manifest)).decode()
    (out / "manifest.json").write_bytes(manifest)
    sig = json.dumps({"chave": 1, "assinatura": signature})
    (out / "manifest.json.sig").write_text(sig, "ascii")
print(base64.b64encode(key.public_key().export_key(format="raw")).decode())
