"""Check both CI providers without changing the source manifest."""

import os
import unittest
from json import dumps, loads
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import build
import release

STABLE = "1.2.3"
BETA = "1.2.4-beta.1"


class BetaTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.component = self.root / "custom_components" / "aqara_e1"
        self.component.mkdir(parents=True)
        self.enterContext(patch.object(build, "COMPONENT", self.component))
        self.enterContext(patch.object(build, "ROOT", self.root))
        self.enterContext(patch.object(release, "ROOT", self.root))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.manifest(BETA)

    def manifest(self, version):
        (self.component / "manifest.json").write_text(dumps({"version": version}))

    def test_both_channels_and_matching_tags(self):
        for version in (STABLE, BETA, "1.2.4-beta.12"):
            self.manifest(version)
            for env in (
                {"CI_COMMIT_BRANCH": "beta"},
                {"GITHUB_REF": "refs/heads/beta"},
                {"GITHUB_BASE_REF": "beta"},
                {"CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "beta"},
                {"GITHUB_REF": f"refs/tags/v{version}"},
                {"CI_COMMIT_TAG": f"v{version}"},
            ):
                with (
                    self.subTest(version=version, env=env),
                    patch.dict(os.environ, env),
                ):
                    self.assertEqual(build.release_version(), version)

    def test_main_and_merge_targets_require_stable(self):
        for env in (
            {"CI_COMMIT_BRANCH": "main"},
            {"CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "main"},
            {"GITHUB_REF": "refs/heads/main"},
            {"GITHUB_BASE_REF": "main", "GITHUB_REF": "refs/pull/42/merge"},
        ):
            with self.subTest(env=env), patch.dict(os.environ, env):
                self.manifest(BETA)
                with self.assertRaisesRegex(ValueError, "main"):
                    build.release_version()
                self.manifest(STABLE)
                self.assertEqual(build.release_version(), STABLE)

    def test_reject_ambiguous_or_malformed_versions(self):
        for version in (
            "1.2.4-beta",
            "1.2.4-beta.0",
            "1.2.4-beta.01",
            "1.2.4-beta.1.2",
            "1.2.4b1",
            "1.2.4-rc.1",
            "v1.2.4",
            "1.02.4",
            "1.2.4-beta.1+local",
        ):
            with (
                self.subTest(version=version),
                self.assertRaisesRegex(ValueError, "Invalid"),
            ):
                self.manifest(version)
                build.release_version()

    def test_reject_stable_or_other_beta_tag(self):
        for env in (
            {"CI_COMMIT_TAG": "v1.2.4"},
            {"GITHUB_REF": "refs/tags/v1.2.4-beta.2"},
            {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2.4"},
        ):
            with (
                self.subTest(env=env),
                patch.dict(os.environ, env),
                self.assertRaisesRegex(ValueError, "must match manifest"),
            ):
                build.release_version()

    def test_install_zip_name_and_internal_version(self):
        data = (self.component / "manifest.json").read_bytes()
        files = {"custom_components/aqara_e1/manifest.json": data}
        with patch.object(build, "component_files", return_value=files):
            archive = build.build()
        self.assertEqual(archive.name, f"aqara-e1-{BETA}.zip")
        with ZipFile(archive) as package:
            self.assertEqual(loads(package.read(next(iter(files))))["version"], BETA)

    def write_docs(self, version=STABLE):
        (self.root / "releases").mkdir(exist_ok=True)
        (self.root / "docs").mkdir(exist_ok=True)
        for v in (version, BETA):
            (self.root / "releases" / f"v{v}.md").write_text(
                f"# Aqara E1 v{v}\n\naqara-e1-{v}.zip\n"
            )
        for name in ("README.md", "docs/guide.en.md", "docs/guide.ru.md"):
            (self.root / name).write_text(
                f"[Notes](releases/v{version}.md) aqara-e1-{version}.zip\n"
            )

    def test_beta_keeps_stable_installation_links(self):
        self.write_docs()
        for v in (STABLE, BETA):
            self.assertEqual(release.verify_docs(v).name, f"v{v}.md")
        with self.assertRaisesRegex(ValueError, "ZIP version"):
            (self.root / "docs/guide.ru.md").write_text(f"aqara-e1-{BETA}.zip")
            release.verify_docs(BETA)

    def test_beta_notes_must_match_zip(self):
        self.write_docs()
        notes = self.root / "releases" / f"v{BETA}.md"
        notes.write_text(f"# Aqara E1 v{BETA}\n\naqara-e1-{STABLE}.zip\n")
        with self.assertRaisesRegex(ValueError, "ZIP version"):
            release.verify_docs(BETA)

    def test_beta_must_target_a_future_release(self):
        for version in ("1.2.4", "1.3.0", BETA):
            self.write_docs(version)
            with self.subTest(version=version), self.assertRaises(ValueError):
                release.verify_docs(BETA)
