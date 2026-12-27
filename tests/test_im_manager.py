"""Exercise the real control socket and supervisor with disposable local workers."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

MANAGER = Path(__file__).resolve().parents[1] / "extensions/weknora/im-runtime/manager.py"
RUN = """
import runpy, sys
from pathlib import Path
root = Path(sys.argv.pop(1))
main = runpy.run_path(sys.argv.pop(1))["main"]
main.__globals__.update(PLUGINS=root/"plugins", STATE=root/"state", RUNTIME=root/"run", STARTUP=1.0)
sys.exit(main())
"""
WORKER = r'''
import json, socketserver, http.server, sys
from pathlib import Path
root = Path(__file__).parents[2]
version = Path(__file__).name[0]
if "--check" in sys.argv:
    sys.exit(1 if version == "b" else 0)
if version == "c":
    sys.exit(1)
class Probe(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(
            ready=0 if version=="d" or (root/"offline").exists() else 3, expected=3,
            busy=int((root/"busy").exists()), synced=True,
        )).encode())
    def log_message(self, *args): pass
print("do not copy raw worker logs",flush=True)
socketserver.UnixStreamServer(str(root / "run/dingtalk.sock"), Probe).serve_forever()
'''


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("run", "state", "plugins/dingtalk"):
            (self.root / name).mkdir(parents=True)
        plugins = self.root/"plugins/dingtalk"
        for ch in "abcde":
            binary = plugins/(ch * 16)
            binary.write_text(f"#!{sys.executable}\n" + WORKER)
            binary.chmod(0o700)
        (plugins/"desired").write_text("a" * 16 + "\n")
        self.cli = [sys.executable, "-B", "-c", RUN, str(self.root), str(MANAGER)]
        self.start()

    def start(self):
        proc = subprocess.Popen([*self.cli, "serve"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, proc)
        self.proc = proc
        for _ in range(80):
            if proc.poll() is not None:
                self.fail(proc.stdout.read().decode())
            if (self.root/"run/dingtalk.sock").exists() and (self.root/"state/control.sock").exists():
                return
            time.sleep(.05)
        self.fail("supervisor failed to start")

    def stop(self, proc):
        if proc.poll() is None:
            proc.terminate()
        output, _ = proc.communicate(timeout=6)
        self.assertNotIn(b"do not copy raw worker logs", output)

    def call(self, *args, success=True):
        result = subprocess.run([*self.cli, *args], capture_output=True, timeout=8)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_publish_restore_and_rollback(self):
        old = self.call("health")
        changed = self.call("reload", "dingtalk", "e" * 16)
        self.assertNotEqual(old["pid"], changed["pid"])
        self.assertEqual(changed["previous"], "a" * 16)
        self.assertEqual(changed["ready"], 3)
        self.stop(self.proc)
        self.start()
        self.assertEqual(self.call("status")["active"], "e" * 16)
        self.assertEqual(self.call("rollback", "dingtalk")["active"], "a" * 16)

    def test_reject_bad_artifact_and_busy_before_disconnect(self):
        pid = self.call("status")["pid"]
        for version in ("../bad", "f" * 16, "b" * 16):
            self.call("reload", "dingtalk", version, success=False)
        (self.root/"busy").touch()
        self.call("reload", "dingtalk", "e" * 16, success=False)
        self.assertEqual(self.call("health")["pid"], pid)

    def test_incomplete_handshakes_prevent_replacement(self):
        pid = self.call("status")["pid"]
        (self.root/"offline").touch()
        self.call("reload", "dingtalk", "e" * 16, success=False)
        self.assertEqual(self.call("health")["pid"], pid)

    def test_restore_previous_on_launch_and_handshake_failures(self):
        for version in ("c", "d"):
            self.call("reload", "dingtalk", version * 16, success=False)
            status = self.call("status", "dingtalk")
            self.assertEqual(status["active"], "a" * 16)
            self.assertEqual(status["ready"], 3)
            self.assertFalse(status["previous"])

    def test_restarts_crashed_worker(self):
        pid = self.call("health")["pid"]
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            result = subprocess.run([*self.cli, "health"], capture_output=True, timeout=4)
            if result.returncode == 0 and json.loads(result.stdout)["pid"] != pid:
                return
            time.sleep(.15)
        self.fail("supervisor did not restore crashed worker")
