"""Items 2 to 6, with real servers on 127.0.0.1 and the ritmelli that PYTHONPATH gives.

    round_fault.py head     the round keeps the fault
    round_fault.py base     the same rounds on the base: no fault, and item 5 writes nothing
    round_fault.py child <folder>     item 5 alone: app.main in the process it must end
"""

import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

VERSION, NEW = "0.900.1", "0.900.2"
SETUP = bytes(range(256)) * 64
wrong = []


def say(ok, text):
    print(f"  {'ok ' if ok else 'BAD'} {text}")
    if not ok:
        wrong.append(text)


def child(folder):
    """What the card answers before the log, so that nothing fails before it."""
    from ritmelli import app
    from ritmelli.machine import protected_folder, update_hook

    sys.frozen = True
    sys.executable = str(Path(folder) / "ritmelli.exe")
    protected_folder.unprotected_reason = lambda: None
    app.version = lambda: VERSION
    hook = update_hook.Config("http://127.0.0.1:9/manifest.json", {1: "key"}, False)
    update_hook.read = lambda: hook
    sys.exit(app.main(["--atualizador"]))


class Release(http.server.BaseHTTPRequestHandler):
    files = {}
    asked = []

    def do_GET(self):
        Release.asked.append(self.path)
        body = Release.files.get(self.path)
        self.send_response(404 if body is None else 200)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *args):
        pass


def serve(tls=None):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
    if tls:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def own_certificate(folder):
    git = Path("C:/Program Files/Git/usr/bin/openssl.exe")
    openssl = shutil.which("openssl") or str(git)
    pem, key = folder / "cert.pem", folder / "key.pem"
    subject = ["-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"]
    made = [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"]
    done = subprocess.run(
        [*made, "-keyout", str(key), "-out", str(pem), *subject],
        capture_output=True,
        text=True,
        env=os.environ | {"MSYS_NO_PATHCONV": "1"},
    )
    assert done.returncode == 0, done.stderr
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem, key)
    trusting = ssl.create_default_context(cafile=str(pem))
    return context, trusting


class Machine:
    def __init__(self):
        self.started = []

    def app_open(self):
        return False

    def alive(self, pid):
        return False

    def launch(self, argv):
        self.started.append([*argv])
        return 4343


def main(label):
    head = label == "head"
    import urllib.request

    from Cryptodome.PublicKey import ECC
    from Cryptodome.Signature import eddsa

    import ritmelli
    from ritmelli import diagnostics
    from ritmelli.update import client, run_state

    print(f"== {label}: {ritmelli.__path__[0]}, Python {sys.version.split()[0]}, {sys.platform}")
    scratch = Path(tempfile.mkdtemp(prefix="Nome Secreto fulano "))
    print(f"  scratch folder: {scratch.name}")
    private = ECC.generate(curve="Ed25519")
    keys = {1: base64.b64encode(private.public_key().export_key(format="raw")).decode()}

    def publish(version, setup):
        installer = {
            "url": f"http://127.0.0.1:{plain}{setup}",
            "sha256": hashlib.sha256(SETUP).hexdigest(),
            "tamanho": len(SETUP),
        }
        fields = {"formato": 1, "app": "ritmelli", "versao": version, "instalador": installer}
        data = json.dumps(fields).encode()
        signature = base64.b64encode(eddsa.new(private, "rfc8032").sign(data)).decode()
        sig = json.dumps({"chave": 1, "assinatura": signature}).encode()
        Release.files = {"/setup.exe": SETUP, "/manifest.json": data, "/manifest.json.sig": sig}
        Release.asked.clear()

    def round_of(folder, url, https_only):
        machine, out = Machine(), io.StringIO()
        config = client.Config(VERSION, folder, url, keys, https_only)
        began = time.monotonic()
        with contextlib.redirect_stdout(out):
            client.run_round(config, machine)
        state = json.loads((folder / run_state.NAME).read_text("utf-8"))
        told = state | ({"fault": "..."} if "fault" in state else {})
        print(f"  the round took {time.monotonic() - began:.1f} s; estado.json: {json.dumps(told, ensure_ascii=False)}")
        for line in out.getvalue().splitlines():
            print(f"    log: {line}")
        return state, machine

    def silent(fault, what):
        """Item 6."""
        text = json.dumps(fault, ensure_ascii=False)
        names = "127.0.0.1", scratch.name, "Nome Secreto", "fulano", scratch.parent.as_posix()
        found = [name for name in names if name in text]
        say(not found, f"6. {what}: the fault holds no address and no folder {found or ''}")

    def shown(fault):
        for each in (fault["fault"], *fault["fault"]["causes"]):
            frames = [f"{f['file']}:{f['line']} {f['function']}{' (ours)' if f['ours'] else ''}" for f in each["frames"]]
            print(f"    {each['type']}: {' > '.join(frames)}")
        print(f"    where {fault['where']}, numbers {fault['fault']['numbers']}")

    context, trusting = own_certificate(scratch)
    plain, secure = serve(), serve(context)
    good, refused = f"http://127.0.0.1:{plain}/manifest.json", f"https://127.0.0.1:{secure}/manifest.json"
    publish(VERSION, "/setup.exe")
    with urllib.request.urlopen(refused, context=trusting) as reply:
        say(reply.status == 200, "control: a client that trusts this certificate gets the manifest over https")

    print("-- 2. a refused certificate")
    folder = scratch / "atualizacao"
    state, _ = round_of(folder, refused, True)
    say(state["estado"] == "parado" and "CERTIFICATE_VERIFY_FAILED" in state["erro"], "2. parado, with erro")
    say(("fault" in state) == head, f"2. fault in the state: {'fault' in state}")
    if head:
        fault = state["fault"]
        shown(fault)
        causes = [each["type"] for each in fault["fault"]["causes"]]
        say(fault["where"] == "check", "2. where is check")
        say(fault["fault"]["type"] == "URLError", "2. the type is URLError")
        say("SSLCertVerificationError" in causes, f"2. SSLCertVerificationError is in causes {causes}")
        say(fault["fault"]["numbers"].get("verify_code") == 18, "2. verify_code is in numbers, 18: a certificate of its own")
        silent(fault, "a refused certificate")

    print("-- 3. a good round after it, on the same folder")
    state, _ = round_of(folder, good, False)
    say(not {"erro", "fault"} & state.keys() and state["estado"] == "parado", "3. neither erro nor fault")
    round_of(folder, refused, True)
    publish(NEW, "/setup.exe")
    state, machine = round_of(folder, good, False)
    say(not {"erro", "fault"} & state.keys() and state["estado"] == "instalando", "3. nor after a round that starts a setup")
    say(len(machine.started) == 1, f"3. the setup started: {[Path(a).name for a in machine.started[0][:1]]}")

    print("-- 2. a signed manifest that passes, and a setup that answers 404")
    folder = scratch / "atualizacao-404"
    publish(NEW, "/gone.exe")
    state, machine = round_of(folder, good, False)
    say(state["estado"] == "parado" and "404" in state["erro"] and not machine.started, "2. parado, with erro, and no setup started")
    say(Release.asked.count("/gone.exe") == 5, f"2. the setup was asked for {Release.asked.count('/gone.exe')} times")
    say(("fault" in state) == head, f"2. fault in the state: {'fault' in state}")
    if head:
        fault = state["fault"]
        shown(fault)
        causes = [each["type"] for each in fault["fault"]["causes"]]
        say(fault["where"] == "download", "2. where is download")
        say(fault["fault"]["type"] == "OSError", "2. the type is OSError")
        say("HTTPError" in causes, f"2. HTTPError is in causes {causes}")
        say(fault["fault"]["numbers"].get("http") == 404, "2. http is 404 in numbers")
        silent(fault, "a 404")

        print("-- 4. diagnostics.described made to raise")
        folder = scratch / "atualizacao-4"
        round_of(folder, refused, True)
        real, calls = diagnostics.described, []

        def broken(*args):
            calls.append(args[1])
            raise RuntimeError("described broke")

        diagnostics.described = broken
        try:
            state, _ = round_of(folder, refused, True)
            say(calls == ["check"], f"4. described was called and raised: {calls}")
            say("CERTIFICATE_VERIFY_FAILED" in state["erro"] and "fault" not in state, "4. the round ended, with erro and no fault")
            say(state["estado"] == "parado", "4. parado")
        finally:
            diagnostics.described = real

    print("-- 5. a folder in the place of atualizador.log")
    before = {"estado": "instalando", "pid": 2147480000, "versao": NEW, "de": VERSION, "log": "instalador-0.900.2.log", "falhas": {}}
    for blocked in (True, False):
        root = scratch / ("app" if blocked else "app-control")
        folder = root / "atualizacao"
        run_state.write(folder, before)
        if blocked:
            (folder / "atualizador.log").mkdir()
        kept = (folder / run_state.NAME).read_bytes()
        done = subprocess.run([sys.executable, __file__, "child", str(root)], capture_output=True, text=True)
        last = (done.stderr.strip().splitlines() or ["(no stderr)"])[-1]
        after = (folder / run_state.NAME).read_bytes()
        state = json.loads(after)
        print(f"  {'a folder in the way' if blocked else 'control, no folder in the way'}: exit {done.returncode}; stderr ends: {last[:160]}")
        if not blocked:
            say(done.returncode == 0 and state["estado"] == "parado", "5. control: with no folder in the way it exits with 0, and the round settles the state")
            continue
        say(done.returncode == 1, "5. it exits with 1, not 0")
        if not head:
            say(after == kept, "5. on the base the state is not written: the same bytes")
            continue
        told = {k: v for k, v in state.items() if k != "fault"}
        print(f"  estado.json: {json.dumps(told, ensure_ascii=False)}")
        fault = state["fault"]
        shown(fault)
        kind = "PermissionError" if sys.platform == "win32" else "IsADirectoryError"
        ours = [f for f in fault["fault"]["frames"] if f["ours"]][-1]
        say(state["erro"].startswith(f"{kind}: "), "5. erro is there")
        say(fault["where"] == "round" and fault["fault"]["type"] == kind, f"5. where is round, the type is {kind}")
        say((ours["file"], ours["function"], ours["line"]) == ("ritmelli/app.py", "_round", 108) or
            (ours["file"], ours["function"], ours["line"]) == ("app.py", "_round", 108), f"5. the last line of ours: {ours}")
        say({k: state[k] for k in before} == before, "5. it still says instalando, and so does the rest")
        say(scratch.name in state["erro"], "6. control: erro does name the folder")
        silent(fault, "a folder in the place of the log")

    shutil.rmtree(scratch)
    print(f"== {label}: {'WRONG: ' + '; '.join(wrong) if wrong else 'OK'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2])
    sys.exit(main(sys.argv[1]))
