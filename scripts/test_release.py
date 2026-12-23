"""Prevent drift between release tags, installation files and notes on both hosts."""

import os
import unittest
from json import loads
from unittest.mock import patch

from build import ROOT, component_files, release_version
from release import public_files, verify_docs


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.version = release_version()

    def test_release_notes_and_download_names(self):
        self.assertEqual(verify_docs(self.version).stem, f"v{self.version}")

    def test_hacs_minimum_matches_oldest_exported_test_environment(self):
        files = public_files(component_files())
        pins = [
            line.removeprefix("homeassistant==")
            for name, data in files.items()
            if name.startswith("requirements-test") and name.endswith(".txt")
            for line in data.decode().splitlines()
            if line.startswith("homeassistant==")
        ]
        self.assertGreaterEqual(len(pins), 2)
        oldest = min(pins, key=lambda version: tuple(map(int, version.split("."))))
        self.assertEqual(loads(files["hacs.json"])["homeassistant"], oldest)

    def test_public_export_keeps_license_and_github_validation(self):
        component = component_files()
        self.assertEqual(
            component["custom_components/aqara_e1/LICENSE"],
            (ROOT / "LICENSE").read_bytes(),
        )
        files = public_files(component)
        for path in (
            "LICENSE",
            ".github/workflows/validate.yml",
            "tests/dial-steps.json",
        ):
            self.assertEqual(files[path], (ROOT / path).read_bytes())
        self.assertNotIn(".gitlab-ci.yml", files)

    def test_public_export_keeps_brand_sources_and_readme_logo(self):
        component = component_files()
        files = public_files(component)
        brand = "custom_components/aqara_e1/brand"
        self.assertIn(f'src="{brand}/logo.png"'.encode(), files["README.md"])
        for suffix in ("", "@2x"):
            for name, source in (("icon", "aqara-e1"), ("logo", "aqara-e1-logo")):
                artwork = f"assets/{source}{suffix}.svg"
                self.assertEqual(files[artwork], (ROOT / artwork).read_bytes())
                path = f"{brand}/{name}{suffix}.png"
                self.assertEqual(files[path], component[path])
            self.assertNotEqual(
                files[f"{brand}/icon{suffix}.png"],
                files[f"{brand}/logo{suffix}.png"],
            )

    def test_host_tags_share_one_version(self):
        tag = f"v{self.version}"
        with patch.dict(
            os.environ,
            {"CI_COMMIT_TAG": tag, "GITHUB_REF": f"refs/tags/{tag}"},
            clear=True,
        ):
            self.assertEqual(release_version(), self.version)

    def test_both_hosts_reject_mismatches(self):
        for env in (
            {"CI_COMMIT_TAG": f"v{self.version}-wrong"},
            {"GITHUB_REF": f"refs/tags/v{self.version}-wrong"},
            {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": self.version},
        ):
            with (
                self.subTest(env=env),
                patch.dict(os.environ, env, clear=True),
                self.assertRaisesRegex(ValueError, "must match manifest"),
            ):
                release_version()
