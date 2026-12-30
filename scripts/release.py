"""Validate the upstream release without executing downloaded code or using write access."""
import argparse
import base64
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CASK = ROOT / "Casks/kiyi.rb"
REPO = "4Noyis/kiyi"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
NS = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"
# Stable Sparkle public key from the independently verified builds 25 and 26.
KEY = "zvBgkrvE1Xuu7sny9FgHsMR9IvyjhjtusVB3JFH06SQ="
BUNDLE = "local.kiyi.desktop"
NUMBER = r"(?:0|[1-9][0-9]{0,8})"
VERSION = rf"{NUMBER}\.{NUMBER}(?:\.{NUMBER})?"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def latest():
    # Only the GitHub API receives the optional read-only job token.
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.pop("RELEASE_READ_TOKEN", None):
        headers["Authorization"] = "Bearer " + token
    with urlopen(Request(API, headers=headers), timeout=30) as response:
        return json.loads(response.read(2_000_000))


def fetch(url, limit):
    # Only fixed GitHub release paths constructed below are requested.
    return subprocess.check_output([
        "curl", "-q", "--fail", "--silent", "--show-error", "--location",
        "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "5",
        "--max-time", "90", "--max-filesize", str(limit), url,
    ])


def verify_signature(data, signature):
    # Standard Ed25519 SubjectPublicKeyInfo header followed by the raw public key.
    key = bytes.fromhex("302a300506032b6570032100") + base64.b64decode(KEY, validate=True)
    sig = base64.b64decode(signature, validate=True)
    require(len(sig) == 64, "Invalid signature length")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "public.der").write_bytes(key)
        (folder / "signature").write_bytes(sig)
        (folder / "payload").write_bytes(data)
        subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER",
                        "-inkey", "public.der", "-rawin", "-in", "payload", "-sigfile", "signature"],
                       cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def verify_package(feed, archive, url, version):
    payload, marker, trailer = feed.partition(b"<!-- sparkle-signatures:")
    match = re.fullmatch(rb"\s*edSignature: (\S+)\s+length: (\d+)\s*-->\s*", trailer)
    require(marker and match and int(match[2]) == len(payload), "Invalid appcast boundary")
    verify_signature(payload, match[1])
    channel, = ET.fromstring(payload).findall("channel")
    item, = channel.findall("item")
    file, = item.findall("enclosure")
    build = item.findtext(NS + "version", "")
    require(channel.findtext(NS + "bundleIdentifier") == BUNDLE
            and item.findtext(NS + "shortVersionString") == version
            and re.fullmatch("[1-9][0-9]*", build)
            and item.find(NS + "channel") is None
            and item.findtext(NS + "hardwareRequirements") == "arm64"
            and item.findtext(NS + "minimumSystemVersion") == "14.0"
            and file.get("url") == url and file.get("length") == str(len(archive)),
            "Unexpected release channel, platform or version")
    verify_signature(archive, file.attrib[NS + "edSignature"])
    with ZipFile(io.BytesIO(archive)) as package:
        info, = [f for f in package.infolist() if f.filename == "Kiyi.app/Contents/Info.plist"]
        require(info.file_size <= 1_000_000, "Unexpected plist size")
        app = plistlib.loads(package.read(info))
    require(app.get("CFBundleIdentifier") == BUNDLE and app.get("SUPublicEDKey") == KEY
            and app.get("CFBundleShortVersionString") == version and app.get("CFBundleVersion") == build
            and app.get("LSMinimumSystemVersion") == "14.0"
            and "KiyiChannel" not in app and "KiyiUpdateTrack" not in app,
            "Signed application does not match the stable feed")


def pin(text):
    version, = re.findall(r'^  version "([^"]+)"$', text, re.M)
    digest, = re.findall(r'^  sha256 "([0-9a-f]{64})"$', text, re.M)
    require(re.fullmatch(VERSION, version), "Invalid cask version")
    return version, digest


def order(version):
    fields = tuple(map(int, version.split(".")))
    return fields + (0,) * (3 - len(fields))


def candidate(release, current, *, verify_current=False, download=fetch):
    tag = release["tag_name"]
    require(release["draft"] is False and release["prerelease"] is False
            and release["published_at"] and re.fullmatch("v" + VERSION, tag),
            "Expected a published stable release")
    version = tag[1:]
    old, previous = current
    require(version == old or order(version) > order(old), "Refusing a downgrade or version alias")
    name = f"Kiyi-{version}-arm64.zip"
    base = f"{DOWNLOAD}/{tag}/"
    assets = {}
    for filename, limit in [(name, 64 * 1024 * 1024), (name + ".sha256", 1024), ("appcast.xml", 512 * 1024)]:
        asset, = [a for a in release["assets"] if a["name"] == filename]
        require(asset["state"] == "uploaded" and 0 < asset["size"] <= limit
                and asset["browser_download_url"] == base + filename
                and re.fullmatch("sha256:[0-9a-f]{64}", asset["digest"]),
                f"Invalid asset metadata for {filename}")
        assets[filename] = asset
    digest = assets[name]["digest"][7:]
    if version == old:
        require(previous == digest, "The same version has a different checksum")
        if not verify_current:
            return None
    else:
        require(previous != digest, "A new version cannot reuse the previous ZIP")

    def checked(filename):
        asset = assets[filename]
        data = download(base + filename, asset["size"])
        require(len(data) == asset["size"] and "sha256:" + sha256(data).hexdigest() == asset["digest"],
                f"Download mismatch for {filename}")
        return data

    require(checked(name + ".sha256").decode("ascii").strip() == f"{digest}  {name}",
            "Checksum sidecar does not match the release")
    verify_package(checked("appcast.xml"), checked(name), base + name, version)
    return None if version == old else (version, digest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-current", action="store_true")
    args = parser.parse_args()
    current = pin(CASK.read_text())
    result = candidate(latest(), current, verify_current=args.verify_current)
    if result:
        version, digest = result
        print(f"Verified Kıyı {version} ({digest})")
        if destination := os.environ.get("GITHUB_OUTPUT"):
            with open(destination, "a") as output:
                print(f"version={version}\ndigest={digest}", file=output)
    else:
        print(f"Kıyı {current[0]} is current. No changes.")


if __name__ == "__main__":
    main()
