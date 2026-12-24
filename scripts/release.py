"""Verify the tested install ZIP and prepare a clean GitHub import with matching notes."""

import re
from base64 import b64decode
from hashlib import sha256
from json import loads
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from build import ROOT, STABLE_VERSION, component_files, release_version, write_file

DIST = ROOT / "dist"
COMPONENT = "custom_components/aqara_e1"
# Only public project files. Never copy a checkout, CI settings or local caches wholesale.
ROOT_FILES = (
    ".github/workflows/check.yml",
    ".github/workflows/validate.yml",
    ".gitignore",
    "LICENSE",
    "README.md",
    "RELEASING.md",
    "hacs.json",
    "pyproject.toml",
    "requirements-test.txt",
    "requirements-test-2026.10.txt",
    "requirements-test-2026.11.txt",
)
PUBLIC_PATTERNS = (
    "assets/*.svg",
    "browser_tests/*.mjs",
    "browser_tests/package*.json",
    "docs/*.md",
    "docs/images/*.svg",
    "docs/images/*.png",
    "releases/*.md",
    "scripts/*.py",
    "tests/*.py",
    "tests/dial-steps.json",
)


def _check_downloads(path: Path, version: str) -> None:
    text = path.read_text(encoding="utf-8")
    downloads = re.findall(r"aqara-e1-([0-9][\w.+-]*)\.zip", text)
    if set(downloads) != {version}:
        raise ValueError(f"Check install ZIP version in {path.name}")


def verify_docs(version: str) -> Path:
    """Keep installation links on stable while the beta exists only in CI."""
    notes = ROOT / "releases" / f"v{version}.md"
    title = notes.read_text(encoding="utf-8").splitlines()[0]
    if title != f"# Aqara E1 v{version}":
        raise ValueError(f"{notes.name} title must match manifest v{version}")
    _check_downloads(notes, version)

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = set(re.findall(r"\]\(releases/v([^/)]+)\.md\)", readme))
    if len(links) != 1:
        raise ValueError("Expected one release version in README.md")
    stable = links.pop()
    if not re.fullmatch(STABLE_VERSION, stable):
        raise ValueError("README.md must link to stable release notes")
    if "-beta." in version:
        target = version.split("-", 1)[0]
        if tuple(map(int, stable.split("."))) >= tuple(map(int, target.split("."))):
            raise ValueError("Beta target must be newer than the documented release")
        _check_downloads(ROOT / "releases" / f"v{stable}.md", stable)
    elif stable != version:
        raise ValueError("Update the release notes link in README.md")
    for name in ("README.md", "docs/guide.en.md", "docs/guide.ru.md"):
        _check_downloads(ROOT / name, stable)
    return notes


def installation(archive: Path, version: str) -> dict[str, bytes]:
    """Reuse the files tested in CI, including generated brand PNGs."""
    expected = component_files()
    with ZipFile(archive) as source:
        if sorted(source.namelist()) != sorted(expected):
            raise ValueError("Incomplete or unexpected files in install ZIP")
        files = {path: source.read(path) for path in expected}
    if loads(files[f"{COMPONENT}/manifest.json"])["version"] != version:
        raise ValueError("Install ZIP and source manifest versions differ")
    for path, data in files.items():
        if expected[path] != data:
            raise ValueError(f"Tested ZIP differs from the checkout: {path}")
    return files


def public_files(files: dict[str, bytes]) -> dict[str, bytes]:
    """Use native PNG screenshots on GitHub, preserving the original pixels."""
    files = files.copy()
    paths = [ROOT / name for name in ROOT_FILES]
    for pattern in PUBLIC_PATTERNS:
        paths.extend(ROOT.glob(pattern))
    for path in paths:
        name = path.relative_to(ROOT).as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError(f"Unexpected link: {name}")
        data = path.read_bytes()
        if name.startswith("docs/images/") and path.suffix == ".svg":
            image = ElementTree.fromstring(data).find(
                "{http://www.w3.org/2000/svg}image"
            )
            if image is None:
                raise ValueError(f"No screenshot in {name}")
            uri = image.attrib["{http://www.w3.org/1999/xlink}href"]
            data = b64decode(uri.removeprefix("data:image/png;base64,"), validate=True)
            name = name.removesuffix(".svg") + ".png"
        elif path.suffix == ".md":
            data = re.sub(rb"(images/[\w-]+)\.svg", rb"\1.png", data)
            data = data.replace(
                b'src="assets/aqara-e1.svg"',
                b'src="custom_components/aqara_e1/brand/icon.png"',
            ).replace(
                b'src="assets/aqara-e1-logo.svg"',
                b'src="custom_components/aqara_e1/brand/logo.png"',
            )
        elif name == ".gitignore":
            data = data.replace(b"/custom_components/aqara_e1/brand/*.png\n", b"")
        if name in files:
            raise ValueError(f"Duplicate export path: {name}")
        files[name] = data
    for name, data in files.items():
        if not name.endswith(".png") and re.search(
            rb"https?://(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)", data
        ):
            raise ValueError(f"Private network URL in {name}")
    return files


def prepare() -> None:
    version = release_version()
    notes = verify_docs(version)
    install = DIST / f"aqara-e1-{version}.zip"
    files = public_files(installation(install, version))
    repo = DIST / f"ha-aqara-e1-{version}-source.zip"
    with ZipFile(repo, "w") as archive:
        for name, data in sorted(files.items()):
            write_file(archive, f"ha-aqara-e1/{name}", data)
    with ZipFile(repo) as archive:
        if bad := archive.testzip():
            raise ValueError(f"Damaged source archive entry: {bad}")
    release = DIST / notes.name
    release.write_bytes(notes.read_bytes())
    checksums = "".join(
        f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in (install, repo, release)
    )
    (DIST / "SHA256SUMS").write_text(checksums, encoding="utf-8")
    print(f"Verified package v{version}")
    print(checksums, end="")


if __name__ == "__main__":
    prepare()
