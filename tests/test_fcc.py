"""Unit tests for fcc.py: scan and check run offline against demo/app."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "flagsmith-config-change", "scripts"))
import fcc  # noqa: E402

APP = os.path.join(ROOT, "demo", "app")
BOT = json.dumps({"model": "claude-haiku-5-5", "temperature": 0.3,
                  "system_prompt": "You are Acme's support assistant. Answer only from this help-centre text: {context}"},
                 separators=(",", ":"))
PRICING = json.dumps({"free": {"price": 0}, "pro": {"price": 19, "features": ["sso", "audit log"]}},
                     separators=(",", ":"))


def contract(flag, value):
    cwd = os.getcwd()
    os.chdir(APP)
    try:
        return fcc.scan(flag, value, fcc.repo_files())
    finally:
        os.chdir(cwd)


class Scan(unittest.TestCase):
    def test_bot_config(self):
        c = contract("support_bot_config", BOT)
        self.assertEqual(len(c["consumers"]), 1)
        self.assertEqual(c["consumers"][0]["parse"], "JSON.parse")
        self.assertEqual(set(c["required"]), {"model", "temperature", "system_prompt"})
        self.assertIn("claude-sonnet-5-5", c["enums"]["model"]["values"])
        self.assertIn("ALLOWED_MODELS", c["enums"]["model"]["source"])
        self.assertEqual(c["placeholders"]["system_prompt"], ["{context}"])

    def test_pricing(self):
        c = contract("pricing_tiers", PRICING)
        self.assertEqual(set(c["required"]), {"free.price", "pro.price", "pro.features"})

    def test_no_consumers_locks_shape(self):
        c = contract("not_in_code", PRICING)
        self.assertEqual(c["consumers"], [])
        self.assertIn("pro.features", c["required"])


class Check(unittest.TestCase):
    def setUp(self):
        self.bot = contract("support_bot_config", BOT)
        self.pricing = contract("pricing_tiers", PRICING)

    def run_check(self, cur, c, raw):
        return fcc.check_value(cur, c, raw)

    def test_valid_model_switch(self):
        ok, probs, _, _, _ = self.run_check(BOT, self.bot, BOT.replace("claude-haiku-5-5", "claude-sonnet-5-5"))
        self.assertTrue(ok, probs)

    def test_unknown_model_gets_closest_fix(self):
        ok, probs, _, fixed, _ = self.run_check(BOT, self.bot, BOT.replace("claude-haiku-5-5", "claude-sonnet-5.5"))
        self.assertFalse(ok)
        self.assertIn("ALLOWED_MODELS", probs[0])
        self.assertEqual(json.loads(fixed)["model"], "claude-sonnet-5-5")

    def test_dropped_placeholder(self):
        short_prompt = json.dumps({"model": "claude-haiku-5-5", "temperature": 0.3,
                                   "system_prompt": "You are Acme's support bot. Be brief."})
        ok, probs, _, fixed, _ = self.run_check(BOT, self.bot, short_prompt)
        self.assertFalse(ok)
        self.assertTrue(any("{context}" in p for p in probs))
        self.assertIn("{context}", json.loads(fixed)["system_prompt"])

    def test_trailing_comma_and_smart_quotes(self):
        bad = '{“model”: "claude-haiku-5-5", "temperature": 0.3, "system_prompt": "x {context}",}'
        ok, probs, _, fixed, _ = self.run_check(BOT, self.bot, bad)
        self.assertFalse(ok)
        self.assertIn("invalid JSON", probs[0])
        self.assertEqual(json.loads(fixed)["model"], "claude-haiku-5-5")

    def test_unrepairable_json(self):
        ok, probs, _, fixed, _ = self.run_check(BOT, self.bot, '{"model": ')
        self.assertFalse(ok)
        self.assertIsNone(fixed)

    def test_removed_key_the_code_reads(self):
        new = json.dumps({"free": {"price": 0}, "pro": {"price": 29}, "team": {"price": 49, "features": ["sso"]}})
        ok, probs, warns, fixed, _ = self.run_check(PRICING, self.pricing, new)
        self.assertFalse(ok)
        self.assertTrue(any("pro.features" in p for p in probs))
        self.assertEqual(json.loads(fixed)["pro"]["features"], ["sso", "audit log"])

    def test_number_sent_as_string(self):
        new = json.dumps({"free": {"price": 0}, "pro": {"price": "29", "features": ["sso"]}})
        ok, probs, _, fixed, _ = self.run_check(PRICING, self.pricing, new)
        self.assertFalse(ok)
        self.assertEqual(json.loads(fixed)["pro"]["price"], 29)

    def test_added_key_is_a_warning(self):
        new = json.dumps({"free": {"price": 0}, "pro": {"price": 19, "features": ["sso"]}, "team": {"price": 49}})
        ok, _, warns, _, _ = self.run_check(PRICING, self.pricing, new)
        self.assertTrue(ok)
        self.assertTrue(any("team" in w for w in warns))

    def test_integer_with_unit(self):
        ok, probs, _, fixed, _ = self.run_check(25, {}, "50MB")
        self.assertFalse(ok)
        self.assertEqual(fixed, "50")

    def test_integer_ok_and_large_change_warns(self):
        ok, _, warns, _, val = self.run_check(25, {}, "50")
        self.assertTrue(ok)
        self.assertEqual(val, 50)
        ok, _, warns, _, _ = self.run_check(25, {}, "5000")
        self.assertTrue(ok)
        self.assertTrue(warns)

    def test_boolean(self):
        self.assertTrue(self.run_check(True, {}, "false")[0])
        self.assertFalse(self.run_check(True, {}, "nope")[0])


class Codes(unittest.TestCase):
    def plan(self, **kw):
        p = {"id": "abc123", "nonce": "n", "flag": "f", "ctx": {"project_id": 1, "env_key": "prodkey"},
             "proposed": "v", "fs_type": "string", "canary": "identity:qa", "fp_before": "x", "proposed_sha": "s"}
        p.update(kw)
        return p

    def test_code_depends_on_phase_value_and_environment(self):
        a = fcc.code_for(self.plan(), "canary")
        self.assertNotEqual(a, fcc.code_for(self.plan(), "rollout"))
        self.assertNotEqual(a, fcc.code_for(self.plan(proposed="w"), "canary"))
        self.assertNotEqual(a, fcc.code_for(self.plan(ctx={"project_id": 1, "env_key": "devkey"}), "canary"))
        self.assertEqual(a, fcc.code_for(self.plan(), "canary"))


def scan_src(flag, value, files):
    import tempfile
    d = tempfile.mkdtemp()
    for name, body in files.items():
        with open(os.path.join(d, name), "w") as fh:
            fh.write(body)
    cwd = os.getcwd()
    os.chdir(d)
    try:
        return fcc.scan(flag, value, fcc.repo_files())
    finally:
        os.chdir(cwd)


class Hardening(unittest.TestCase):
    def test_dynamic_key_locks_shape(self):
        js = "const plans = JSON.parse(flags.getFeatureValue('pricing_tiers'));\n" \
             "const a = plans.free.price;\nconst b = plans[user.plan].price;\n"
        c = scan_src("pricing_tiers", PRICING, {"p.js": js})
        self.assertTrue(c["shape_locked"])
        no_price = json.dumps({"free": {"price": 0}, "pro": {"features": ["sso", "audit log"]}})
        self.assertFalse(fcc.check_value(PRICING, c, no_price)[0])

    def test_python_format_braces(self):
        cur = json.dumps({"system_prompt": "Answer from {context}"})
        py = "import json\ncfg = json.loads(flags.get_feature_value('bot'))\nprompt = cfg['system_prompt'].format(context=docs)\n"
        c = scan_src("bot", cur, {"bot.py": py})
        self.assertTrue(c["formats"])
        bad = json.dumps({"system_prompt": 'Answer from {context}. Reply as {"answer": "..."}'})
        self.assertFalse(fcc.check_value(cur, c, bad)[0])

    def test_python_dynamic_index_locks_shape(self):
        py = "import json\ncfg = json.loads(flags.get_feature_value('pricing_tiers'))\nprice = cfg['free']['price']\nt = cfg[user.plan]\n"
        c = scan_src("pricing_tiers", PRICING, {"p.py": py})
        self.assertTrue(c["shape_locked"])

    def test_format_braces_plain_string(self):
        py = "p = flags.get_feature_value('greeting')\nmsg = p.format(name=n)\n"
        c = scan_src("greeting", "Hi {name}", {"g.py": py})
        self.assertTrue(c["formats"])
        self.assertFalse(fcc.check_value("Hi {name}", c, 'Hi {name}, reply {"a":1}')[0])
        self.assertFalse(fcc.check_value("Hi {name}", c, "Hi {{name}}")[0])
        self.assertTrue(fcc.check_value("Hi {name}", c, "Hello {name}!")[0])

    def test_repeated_code_rejected(self):
        with self.assertRaises(SystemExit):
            fcc.main(["apply", "f", "--phase", "canary", "--code", "aaaaaa", "--code", "bbbbbb"])

    def test_pass_along_locks_shape(self):
        js = "const cfg = JSON.parse(flags.getFeatureValue('pricing_tiers'));\nshow(cfg.free.price);\nrender(cfg);\n"
        c = scan_src("pricing_tiers", PRICING, {"a.js": js})
        self.assertTrue(c["shape_locked"])

    def test_array_item_keys(self):
        cur = json.dumps({"tiers": [{"name": "free", "price": 0}, {"name": "pro", "price": 19}]})
        c = scan_src("tiers_cfg", cur, {})
        bad = json.dumps({"tiers": [{"name": "free", "price": 0}, {"name": "pro"}]})
        self.assertFalse(fcc.check_value(cur, c, bad)[0])


    def test_numeric_text_must_stay_numeric(self):
        c = {"numeric": True}
        self.assertFalse(fcc.check_value("50", c, "fifty")[0])
        self.assertTrue(fcc.check_value("50", c, "75")[0])

    def test_array_item_types(self):
        c = contract("pricing_tiers", PRICING)
        bad = json.dumps({"free": {"price": 0}, "pro": {"price": 19, "features": ["sso", 2]}})
        ok, probs, _, _, _ = fcc.check_value(PRICING, c, bad)
        self.assertFalse(ok)
        self.assertTrue(any("features" in p for p in probs))

    def test_word_matching(self):
        self.assertTrue(fcc.words("beta-testers") & fcc.CANARY_WORDS)
        self.assertFalse(fcc.words("Qatar users") & fcc.CANARY_WORDS)
        self.assertFalse(fcc.words("Development") & fcc.PROD_WORDS)


    def test_nan_is_not_json(self):
        c = contract("support_bot_config", BOT)
        bad = '{"model":"claude-haiku-5-5","temperature":NaN,"system_prompt":"x {context}"}'
        ok, probs, _, _, _ = fcc.check_value(BOT, c, bad)
        self.assertFalse(ok)
        self.assertIn("NaN", probs[0])

    def test_consumer_without_named_keys_locks_shape(self):
        import tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "app.js"), "w") as fh:
            fh.write("render(flags.getFeatureValue('pricing_tiers'))\n")
        cwd = os.getcwd()
        os.chdir(d)
        try:
            c = fcc.scan("pricing_tiers", PRICING, fcc.repo_files())
        finally:
            os.chdir(cwd)
        self.assertEqual(len(c["consumers"]), 1)
        self.assertTrue(c["shape_locked"])
        ok, probs, _, _, _ = fcc.check_value(PRICING, c, "{}")
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
