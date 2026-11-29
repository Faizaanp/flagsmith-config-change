"""End-to-end tests of fcc's write path (plan, canary, rollout, rollback, drift) against a fake Flagsmith CLI."""
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FCC = os.path.join(ROOT, "skills", "flagsmith-config-change", "scripts", "fcc.py")
OLD = json.dumps({"model": "claude-haiku-5-5", "temperature": 0.3, "system_prompt": "Answer from {context}"},
                 separators=(",", ":"))
NEW = OLD.replace("claude-haiku-5-5", "claude-sonnet-5-5")
APP = ("const ALLOWED_MODELS = ['claude-haiku-5-5', 'claude-sonnet-5-5'];\n"
       "const botConfig = JSON.parse(flags.getFeatureValue('bot_cfg'));\n"
       "use(botConfig.model, botConfig.temperature, botConfig.system_prompt.replace('{context}', docs));\n")


class WritePath(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        bindir = os.path.join(self.dir, "bin")
        os.makedirs(bindir)
        shim = os.path.join(bindir, "flagsmith")
        with open(shim, "w") as fh:
            fh.write(f"#!/bin/sh\nexec '{sys.executable}' '{os.path.join(ROOT, 'tests', 'fake_flagsmith.py')}' \"$@\"\n")
        os.chmod(shim, os.stat(shim).st_mode | stat.S_IEXEC)
        self.state = os.path.join(self.dir, "state.json")
        self.write_state({"name": "bot_cfg", "flag": {"value": OLD, "enabled": True}, "identities": {},
                          "segments": {}, "known_identities": ["qa-lead"]})
        self.repo = os.path.join(self.dir, "repo")
        os.makedirs(self.repo)
        with open(os.path.join(self.repo, "bot.js"), "w") as fh:
            fh.write(APP)
        self.env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"], FAKE_FS_STATE=self.state)
        self.env.pop("FLAGSMITH_API_KEY", None)

    def write_state(self, st):
        with open(self.state, "w") as fh:
            json.dump(st, fh)

    def read_state(self):
        with open(self.state) as fh:
            return json.load(fh)

    def fcc(self, *args):
        p = subprocess.run([sys.executable, FCC, *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def propose(self, value):
        with open(os.path.join(self.repo, ".flagsmith-change", "bot_cfg", "proposed.txt"), "w") as fh:
            fh.write(value)

    def code(self, text):
        return re.findall(r"APPROVE ([0-9a-f]{6})", text)[-1]

    def plan(self):
        rc, outp = self.fcc("preflight", "bot_cfg")
        self.assertEqual(rc, 0, outp)
        self.propose(NEW)
        rc, outp = self.fcc("plan", "bot_cfg", "--canary", "identity:qa-lead")
        self.assertEqual(rc, 0, outp)
        return self.code(outp)

    def test_full_change_and_rollback(self):
        c1 = self.plan()
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "canary", "--code", "000000")
        self.assertIn("BLOCKED", outp)
        self.assertEqual(self.read_state()["identities"], {})
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "canary", "--code", c1)
        self.assertEqual(rc, 0, outp)
        self.assertEqual(self.read_state()["identities"], {"qa-lead": NEW})
        self.assertEqual(self.read_state()["flag"]["value"], OLD)
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "rollout", "--code", self.code(outp))
        self.assertEqual(rc, 0, outp)
        self.assertIn("APPLIED", outp)
        st = self.read_state()
        self.assertEqual(st["flag"]["value"], NEW)
        self.assertEqual(st["identities"], {})
        rc, outp = self.fcc("rollback", "bot_cfg")
        rc, outp = self.fcc("rollback", "bot_cfg", "--code", self.code(outp))
        self.assertEqual(rc, 0, outp)
        self.assertEqual(self.read_state()["flag"]["value"], OLD)
        records = os.listdir(os.path.join(self.repo, "config-changes"))
        self.assertEqual(len(records), 1)

    def test_drift_blocks_the_write(self):
        c1 = self.plan()
        st = self.read_state()
        st["flag"]["value"] = OLD.replace("0.3", "0.9")  # someone else changed it after the plan
        self.write_state(st)
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "canary", "--code", c1)
        self.assertIn("DRIFT", outp)
        self.assertEqual(self.read_state()["identities"], {})

    def test_failing_value_never_planned(self):
        self.fcc("preflight", "bot_cfg")
        self.propose(OLD.replace("claude-haiku-5-5", "claude-sonnet-5.5"))
        rc, outp = self.fcc("plan", "bot_cfg", "--canary", "identity:qa-lead")
        self.assertEqual(rc, 3)
        self.assertIn("FAIL", outp)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".flagsmith-change", "bot_cfg", "plan.json")))

    def test_unknown_canary_identity_blocked(self):
        self.fcc("preflight", "bot_cfg")
        self.propose(NEW)
        rc, outp = self.fcc("plan", "bot_cfg", "--canary", "identity:qa-led")
        self.assertIn("never been seen", outp)

    def test_failed_environment_write_keeps_canary_and_reports(self):
        c1 = self.plan()
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "canary", "--code", c1)
        st = self.read_state()
        st["fail_writes"] = True
        self.write_state(st)
        rc, outp = self.fcc("apply", "bot_cfg", "--phase", "rollout", "--code", self.code(outp))
        self.assertIn("FAILED", outp)
        self.assertEqual(self.read_state()["flag"]["value"], OLD)


if __name__ == "__main__":
    unittest.main()
