"""Local supervisor. Only the host installs binaries, only the supervisor starts them."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time

PLUGINS = Path("/plugins")
STATE = Path("/state")
RUNTIME = Path("/run/sy-im")
STARTUP = 45
CHANNELS = ("dingtalk",)
STOP = threading.Event()


class Failure(Exception):
    pass


def probe(name):
    with contextlib.closing(http.client.HTTPConnection("localhost", timeout=1)) as connection:
        connection.sock = socket.socket(socket.AF_UNIX)
        connection.sock.settimeout(1)
        connection.sock.connect(str(RUNTIME / f"{name}.sock"))
        connection.request("GET", "/health")
        with connection.getresponse() as response:
            if response.status == 200:
                data = json.loads(response.read(4096))
                keys = ("ready", "expected", "busy")
                if (isinstance(data, dict) and type(data.get("synced")) is bool and
                        all(type(data.get(k)) is int and data[k] >= 0 for k in keys)):
                    return {k: data[k] for k in (*keys, "synced")}
    raise Failure("worker health check failed")


def safe_logs(stream, name):
    # The DingTalk SDK can include sensitive URLs in errors. Never forward raw lines.
    with stream:
        for line in iter(lambda: stream.readline(8192), b""):
            match = re.search(rb"\[sy-im\] dingtalk stream ready channel_ref=([0-9a-f]{12})\b", line)
            if match:
                print(f"[sy-im] {name} stream ready channel_ref={match[1].decode()}", flush=True)


class Slot:
    def __init__(self, name):
        self.name = name
        self.folder = PLUGINS / name
        self.state = STATE / f"{name}.json"
        self.lock = threading.Lock()
        self.process = None
        self.next_start = 0
        if self.state.is_file():
            saved = json.loads(self.state.read_text())
            self.active, self.previous = saved["active"], saved["previous"]
        else:
            self.active, self.previous = (self.folder / "desired").read_text().strip(), ""
            self.binary(self.active)
            self.persist(self.active, "")

    def binary(self, version):
        if not re.fullmatch("[0-9a-f]{16}", version):
            raise Failure("invalid version")
        path = self.folder / version
        if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK):
            raise Failure("version not installed")
        return path

    def persist(self, active, previous):
        pending = self.state.with_suffix(".new")
        with pending.open("w") as output:
            json.dump({"active": active, "previous": previous}, output)
            output.flush()
            os.fsync(output.fileno())
        pending.replace(self.state)
        self.active, self.previous = active, previous

    def launch(self, version):
        binary = self.binary(version)
        if STOP.is_set():
            raise Failure("supervisor stopping")
        (RUNTIME / f"{self.name}.sock").unlink(missing_ok=True)
        self.process = subprocess.Popen([binary], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT)
        threading.Thread(target=safe_logs, args=(self.process.stdout, self.name), daemon=True).start()
        print(f"[sy-im] {self.name} started version={version} pid={self.process.pid}", flush=True)

    def stop(self):
        p = self.process
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        self.process = None
        (RUNTIME / f"{self.name}.sock").unlink(missing_ok=True)

    def supervise(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.process and self.process.poll() is None:
                return
            if time.monotonic() >= self.next_start:
                self.next_start = time.monotonic() + 2
                self.launch(self.active)
        except (Failure, OSError):
            print(f"[sy-im] {self.name} restart failed", flush=True)
        finally:
            self.lock.release()

    def status(self):
        p = self.process
        if not p or p.poll() is not None:
            raise Failure("worker not running")
        try:
            state = probe(self.name)
        except (OSError, ValueError, http.client.HTTPException):
            raise Failure("worker not responding") from None
        if p is not self.process or p.poll() is not None:
            raise Failure("worker changed during check")
        return dict(channel=self.name, pid=p.pid, active=self.active, previous=self.previous, **state)

    def start_and_wait(self, version, before):
        self.launch(version)
        until = time.monotonic() + STARTUP
        while not STOP.wait(.2) and time.monotonic() < until:
            if self.process.poll() is not None:
                raise Failure("worker exited")
            try:
                state = self.status()
            except Failure:
                continue
            if (state["synced"] and state["expected"] == before["expected"]
                    and state["ready"] == before["expected"]):
                return state
        raise Failure("worker did not restore channel handshakes")

    def switch(self, candidate):
        if not self.lock.acquire(blocking=False):
            raise Failure("channel already switching")
        try:
            if candidate is None:
                if not self.previous:
                    raise Failure("no previous version")
                candidate = self.previous
            binary = self.binary(candidate)
            try:
                subprocess.run([binary, "--check"], check=True, timeout=10, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                raise Failure("worker self-check failed") from None
            before = self.status()
            if not before["synced"] or before["busy"] or before["ready"] != before["expected"]:
                raise Failure("channel not synchronized or busy")
            self.stop()
            try:
                state = self.start_and_wait(candidate, before)
                if self.active != candidate:
                    self.persist(candidate, self.active)
                return dict(state, active=self.active, previous=self.previous)
            except (Failure, OSError):
                self.stop()
                try:
                    self.start_and_wait(self.active, before)
                except (Failure, OSError):
                    raise Failure("release failed, previous version selected but not ready") from None
                raise Failure("release failed, previous version restored") from None
        finally:
            self.lock.release()


class Control(socketserver.StreamRequestHandler):
    def execute(self, args):
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise Failure("invalid arguments")
        match args:
            case ["health"] | ["status"]:
                return self.server.slots["dingtalk"].status()
            case ["status", name] if name in self.server.slots:
                return self.server.slots[name].status()
            case ["reload", name, version] if name in self.server.slots:
                return self.server.slots[name].switch(version)
            case ["rollback", name] if name in self.server.slots:
                return self.server.slots[name].switch(None)
        raise Failure("unknown command or channel")

    def handle(self):
        self.connection.settimeout(3)
        try:
            reply = self.execute(json.loads(self.rfile.readline(1024)))
        except Failure as error:
            reply = {"error": str(error)}
        except (OSError, ValueError):
            reply = {"error": "control request failed"}
        with contextlib.suppress(OSError):
            self.wfile.write(json.dumps(reply).encode() + b"\n")


def serve(path):
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: STOP.set())
    path.unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(path), Control) as server:
        path.chmod(0o600)
        server.timeout = .4
        server.slots = {name: Slot(name) for name in CHANNELS}
        try:
            while not STOP.is_set():
                for slot in server.slots.values():
                    slot.supervise()
                server.handle_request()
        finally:
            path.unlink(missing_ok=True)
            for slot in server.slots.values():
                with slot.lock:
                    slot.stop()


def main():
    args = sys.argv[1:]
    path = STATE / "control.sock"
    if args == ["serve"]:
        return serve(path)
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(150 if args and args[0] in ("reload", "rollback") else 3)
            client.connect(str(path))
            client.sendall(json.dumps(args).encode() + b"\n")
            with client.makefile("rb") as response:
                reply = json.loads(response.readline(4096))
    except (OSError, ValueError):
        reply = {"error": "supervisor unavailable"}
    print(json.dumps(reply))
    return int("error" in reply)


if __name__ == "__main__":
    sys.exit(main())
