"""Build the HA brand files and the installable Aqara E1 archive."""

from base64 import b64decode
from json import loads
from os import environ
from pathlib import Path
from re import fullmatch
from struct import unpack
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "aqara_e1"
_NUMBER = r"(?:0|[1-9][0-9]*)"
STABLE_VERSION = rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"


def release_version() -> str:
    """Use one version for GitLab, GitHub and Home Assistant."""
    version = loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))[
        "version"
    ]
    if not isinstance(version, str) or not fullmatch(
        rf"{STABLE_VERSION}(?:-beta\.[1-9][0-9]*)?", version
    ):
        raise ValueError(f"Invalid manifest version: {version}")
    git_ref = environ.get("GITHUB_REF", "")
    # Check the target as well. PR and MR pipelines use a temporary merge ref.
    if "-beta." in version and (
        git_ref == "refs/heads/main"
        or environ.get("GITHUB_BASE_REF") == "main"
        or environ.get("CI_COMMIT_BRANCH") == "main"
        or environ.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME") == "main"
    ):
        raise ValueError("A beta manifest cannot be built for main")
    tags = [environ.get("CI_COMMIT_TAG")]
    if git_ref.startswith("refs/tags/"):
        tags.append(git_ref.removeprefix("refs/tags/"))
    if environ.get("GITHUB_REF_TYPE") == "tag":
        tags.append(environ["GITHUB_REF_NAME"])
    for tag in tags:
        if tag and tag != f"v{version}":
            raise ValueError(f"Release tag {tag} must match manifest v{version}")
    return version


def write_file(archive: ZipFile, name: str, data: bytes) -> None:
    """Make archives independent of checkout dates, file modes and host OS."""
    member = ZipInfo(name)
    member.create_system = 3
    member.external_attr = 0o100644 << 16
    archive.writestr(member, data, compress_type=ZIP_DEFLATED)


def _brand_png(artwork: Path, width: int, height: int) -> bytes:
    """Extract a PNG and reject an accidental icon/logo or resolution swap."""
    image = ElementTree.parse(artwork).find("{http://www.w3.org/2000/svg}image")
    if image is None:
        raise ValueError(f"No embedded image in {artwork}")
    uri = image.attrib["{http://www.w3.org/1999/xlink}href"]
    raw = b64decode(uri.removeprefix("data:image/png;base64,"), validate=True)
    if (
        len(raw) < 24
        or not raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or unpack(">II", raw[16:24]) != (width, height)
    ):
        raise ValueError(f"Expected a {width}x{height} PNG in {artwork}")
    return raw


def build_brand() -> None:
    """Package square icons and landscape logos at both HA resolutions."""
    brand = COMPONENT / "brand"
    brand.mkdir(exist_ok=True)
    for suffix, scale in (("", 1), ("@2x", 2)):
        for name, source, width, height in (
            ("icon", "aqara-e1", 256, 256),
            ("logo", "aqara-e1-logo", 480, 144),
        ):
            artwork = ROOT / "assets" / f"{source}{suffix}.svg"
            raw = _brand_png(artwork, width * scale, height * scale)
            (brand / f"{name}{suffix}.png").write_bytes(raw)


def component_files() -> dict[str, bytes]:
    """Include the complete component and only the four generated brand images."""
    build_brand()
    # Keep the MIT notice with both ZIP and Marketplace installations.
    files = {"custom_components/aqara_e1/LICENSE": (ROOT / "LICENSE").read_bytes()}
    for glob in (
        "*.py",
        "*.json",
        "translations/*.json",
        "frontend/*.js",
        "brand/*.png",
    ):
        for path in COMPONENT.glob(glob):
            if path.parent.name == "brand" and not fullmatch(
                r"(icon|logo)(@2x)?\.png", path.name
            ):
                raise ValueError(f"Unexpected brand file: {path}")
            if path.is_symlink() or not path.resolve().is_relative_to(COMPONENT):
                raise ValueError(f"Unexpected link: {path}")
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    return files


def build() -> Path:
    version = release_version()
    target = ROOT / "dist" / f"aqara-e1-{version}.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(component_files().items()):
            write_file(archive, name, data)
    with ZipFile(target) as archive:
        if bad_file := archive.testzip():
            raise ValueError(f"Bad archive entry {bad_file}")
    return target


if __name__ == "__main__":
    print(build())
