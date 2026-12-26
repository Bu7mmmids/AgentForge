import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentforge.cli import SkillError, main
from agentforge.packages import resolve
from agentforge.registry import (
    NoRedirect,
    catalog_bundle,
    digest,
    fetch_bundle,
    load_bundle,
    make_bundle,
    parse_bundle,
    unpack_bundle,
)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.registry = self.root / "source"
        self.registry.mkdir()
        self.make("alpha", "1.0.0", {})
        self.make("beta", "1.0.0", {"alpha": "1.0.0"})

    def make(self, name, version, deps):
        root = self.registry / name / version
        (root / name).mkdir(parents=True)
        (root / name / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: test\n---\nReview.\n", encoding="utf-8"
        )
        (root / "package.json").write_text(
            json.dumps(dict(name=name, version=version, requires=deps, profile="portable")),
            encoding="utf-8",
        )

    def raw(self):
        return make_bundle(self.registry)

    def test_deterministic_pack_preview_and_unpack(self):
        raw = self.raw()
        self.assertEqual(raw, self.raw())
        records = parse_bundle(raw)
        self.assertEqual(len(catalog_bundle(records)), 2)
        destination = self.root / "unpacked"
        unpack_bundle(records, destination)
        self.assertFalse(destination.exists())
        unpack_bundle(records, destination, True)
        self.assertEqual(
            resolve(self.registry, ["beta@1.0.0"]), resolve(destination, ["beta@1.0.0"])
        )
        with self.assertRaises(SkillError):
            unpack_bundle(records, destination, True)

    def test_reject_corruption_path_traversal_duplicate_and_conflicts(self):
        obj = json.loads(self.raw())
        for mutation in ("digest", "path", "duplicate", "missing", "cycle", "encoding"):
            data = json.loads(json.dumps(obj))
            entry = data["entries"][0]
            if mutation == "digest":
                entry["files"]["SKILL.md"]["sha256"] = "0" * 64
            elif mutation == "path":
                entry["files"]["../escape"] = entry["files"]["SKILL.md"]
            elif mutation == "duplicate":
                data["entries"].append(entry)
            elif mutation == "missing":
                entry["requires"] = {"absent": "1.0.0"}
            elif mutation == "cycle":
                entry["requires"] = {"beta": "1.0.0"}
            elif mutation == "encoding":
                entry["files"]["SKILL.md"]["data"] = "!!!"
            with self.subTest(mutation=mutation), self.assertRaises(SkillError):
                parse_bundle(json.dumps(data).encode())

    def test_invalid_manifest_unpacks_nothing(self):
        obj = json.loads(self.raw())
        data = b"invalid manifest"
        obj["entries"][0]["files"]["SKILL.md"] = {
            "data": base64.b64encode(data).decode(),
            "sha256": digest(data),
        }
        records = parse_bundle(json.dumps(obj).encode())
        path = self.root / "unpacked"
        with self.assertRaises(SkillError):
            unpack_bundle(records, path, True)
        self.assertFalse(path.exists())

    def test_fetch_uses_fixed_pinned_https_and_checks_digest_before_write(self):
        raw = self.raw()
        output = self.root / "bundle.json"
        with patch("agentforge.registry.urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = raw
            with self.assertRaises(SkillError):
                fetch_bundle("owner/repo", "a" * 40, "b" * 64, output)
            self.assertFalse(output.exists())
            fetch_bundle("owner/repo", "a" * 40, digest(raw), output)
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(
                req.full_url,
                f"https://raw.githubusercontent.com/owner/repo/{'a' * 40}/registry/bundle.json",
            )
            self.assertEqual(load_bundle(output), parse_bundle(raw))
            self.assertIsInstance(opener.call_args.args[0], NoRedirect)

    def test_fetch_bad_inputs_and_redirect(self):
        with patch("agentforge.registry.urllib.request.build_opener") as opener:
            for repo, commit in (
                ("https://evil.test/x", "a" * 40),
                ("owner/repo", "main"),
                ("owner/../repo", "a" * 40),
            ):
                with self.assertRaises(SkillError):
                    fetch_bundle(repo, commit, "b" * 64, self.root / "output")
            opener.assert_not_called()
        with self.assertRaises(SkillError):
            NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.test")

    def test_shipped_bundle_matches_sources(self):
        registry = Path(__file__).resolve().parents[1] / "registry"
        self.assertEqual(make_bundle(registry), (registry / "bundle.json").read_bytes())

    def test_cli_roundtrip(self):
        output = self.root / "bundle.json"
        self.assertEqual(
            main(["registry", "pack", "--registry", str(self.registry), "--output", str(output)]), 0
        )
        self.assertEqual(main(["registry", "inspect", str(output)]), 0)
        path = self.root / "registry-out"
        self.assertEqual(
            main(["registry", "unpack", str(output), "--output", str(path), "--apply"]), 0
        )
        self.assertTrue((path / "alpha/1.0.0/alpha/SKILL.md").is_file())
