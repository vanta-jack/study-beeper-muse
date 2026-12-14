"""Offline checks for the agent skills: Agent Skills frontmatter, .env loading and drift detection."""
import importlib.util, json, os, re, sys, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SKILLS = os.path.join(ROOT, ".agents", "skills")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import env_config  # noqa: E402


def frontmatter(path):
    with open(path) as fh:
        m = re.match(r"^---\n(.*?)\n---\n", fh.read(), re.S)
    fields = {}
    for line in m.group(1).splitlines():
        if line and not line.startswith(" ") and ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()
    return fields


def load_discover():
    spec = importlib.util.spec_from_file_location(
        "discover", os.path.join(SKILLS, "muse-beeper-update", "scripts", "discover.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SkillFormat(unittest.TestCase):
    def _check_skill(self, directory, name, require_openai_yaml=True):
        fm = frontmatter(os.path.join(directory, "SKILL.md"))
        self.assertEqual(fm["name"], name)
        self.assertRegex(fm["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertTrue(0 < len(fm["description"]) <= 1024)
        self.assertLessEqual(len(fm.get("compatibility", "")), 500)
        if require_openai_yaml:
            self.assertTrue(os.path.exists(os.path.join(directory, "agents", "openai.yaml")))

    def test_skills_follow_agent_skills_spec(self):
        for name in ("muse-beeper-verify", "muse-beeper-update", "updating-skills", "vendor-porting-guide"):
            self._check_skill(os.path.join(SKILLS, name), name, require_openai_yaml=True)

    def test_devin_vendor_skills_follow_spec(self):
        devin_skills = os.path.join(ROOT, ".devin", "skills")
        for name in ("muse-beeper-verify", "muse-beeper-update", "updating-skills"):
            self._check_skill(os.path.join(devin_skills, name), name, require_openai_yaml=False)

    def test_agents_md_skill_registry_lists_vendors(self):
        text = open(os.path.join(ROOT, "AGENTS.md")).read()
        self.assertIn("updating-skills", text)
        self.assertIn("vendor-porting-guide", text)
        self.assertIn("## Skill Registry", text)
        self.assertIn("| `.agents/` |", text)
        self.assertIn("| `.devin/` |", text)


class EnvConfig(unittest.TestCase):
    def test_env_file_and_overrides(self):
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as f:
            f.write("# c\nMUSE_EMAIL=m@example.com\nBEEPER_EMAIL='b@example.com'\nMUSE_COOKIES=\n")
        saved = {k: os.environ.pop(k, None) for k in ("MUSE_EMAIL", "BEEPER_EMAIL", "MUSE_COOKIES")}
        os.environ["BEEPER_EMAIL"] = "override@example.com"
        try:
            cfg = env_config.load_env(f.name)
            self.assertEqual(cfg["MUSE_EMAIL"], "m@example.com")
            self.assertEqual(cfg["BEEPER_EMAIL"], "override@example.com")
            self.assertEqual(cfg["MUSE_COOKIES"], env_config.DEFAULTS["MUSE_COOKIES"])
        finally:
            os.unlink(f.name)
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v

    def test_example_lists_both_accounts(self):
        keys = {l.split("=")[0] for l in open(os.path.join(ROOT, ".env.example")) if "=" in l and not l.startswith("#")}
        self.assertTrue({"MUSE_EMAIL", "BEEPER_EMAIL"} <= keys)


class Drift(unittest.TestCase):
    def setUp(self):
        self.d = load_discover()
        self.d.report.update(checks={}, drift=[])
        self.tmp = tempfile.mkdtemp()

    def write_bundle(self, js):
        os.makedirs(os.path.join(self.tmp, "js-chunks"), exist_ok=True)
        open(os.path.join(self.tmp, "js-chunks", "a.js"), "w").write(js)
        return os.path.join(self.tmp, "js-chunks")

    def test_route_changes_are_reported(self):
        routes = [json.loads(l) for l in open(os.path.join(ROOT, "docs", "2026-12-03-study", "rpc-routes.jsonl"))]
        js = "".join(
            '{method:"%s",httpMethod:"%s",path:"%s"%s%s}' % (
                r["method"], r["httpMethod"],
                "/api/v2/session/list" if r["method"] == "sessions.list" else r["path"],
                ',service:"%s"' % r["service"] if r["service"] != "daemon" else "",
                ",noiseOnly:!0" if r["noiseOnly"] else "")
            + ("" if not r["streamMode"] else "") for r in routes if r["method"] != "chat.cancel")
        js += '{method:"brand.new",httpMethod:"GET",path:"/brand/new"}'
        self.d.step_routes(self.write_bundle(js), self.tmp)
        kinds = {(x["what"], x.get("method")) for x in self.d.report["drift"]}
        self.assertIn(("added", "brand.new"), kinds)
        self.assertIn(("removed", "chat.cancel"), kinds)
        self.assertIn(("baseline route moved", "sessions.list"), kinds)

    def test_probes_flag_missing_and_new_noise_names(self):
        self.d.step_probes(self.write_bundle('"Noise_IK_25519_ChaChaPoly_BLAKE2s" "/api/auth/check"'))
        probes = {x.get("probe") for x in self.d.report["drift"]}
        self.assertIn("noise.protocol", probes)
        self.assertIn("http.vm_wake", probes)
        self.assertTrue(any(x["what"] == "Noise protocol names in bundle" for x in self.d.report["drift"]))

    def test_recommendation_escalates_to_rebuild(self):
        r = self.d.recommend
        add = {"area": "routes", "severity": "additive"}
        brk = lambda a: {"area": a, "severity": "breaking"}
        self.assertEqual(r([]), "none")
        self.assertEqual(r([], incomplete=True), "incomplete")
        self.assertEqual(r([add], incomplete=True), "record")
        self.assertEqual(r([add]), "record")
        self.assertEqual(r([add, brk("routes")]), "patch")
        self.assertEqual(r([brk("routes"), brk("protos"), brk("probes")]), "rebuild")
        self.assertEqual(r([add, {"area": "probes", "severity": "model"}]), "rebuild")
        self.assertEqual(self.d.severity("probes", "x", probe="noise.protocol"), "model")
        self.assertEqual(self.d.severity("protos", "missing from bundle", file="noise_transport.proto.desc"), "model")
        self.assertEqual(self.d.severity("routes", "baseline route moved", method="sessions.list"), "breaking")

    def test_extract_chunk_urls_handles_html_and_turbopack_refs(self):
        sample = 'src="/_next/static/chunks/main.js" ["static/immutable/chunks/abc123.js"]'
        urls = self.d.extract_chunk_urls(sample)
        self.assertIn("https://muse.ai/_next/static/chunks/main.js", urls)
        self.assertIn("https://muse.ai/_next/static/immutable/chunks/abc123.js", urls)


if __name__ == "__main__":
    unittest.main()
