import base64
from hashlib import sha256
import io
from pathlib import Path
import plistlib
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import release
from update import update


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        # These keys are disposable test fixtures. No production signing material is used.
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.openssl("genpkey", "-algorithm", "ED25519", "-out", "test.key")
        raw = self.openssl("pkey", "-in", "test.key", "-pubout", "-outform", "DER")[-32:]
        key = base64.b64encode(raw).decode()
        replace = patch.object(release, "KEY", key)
        replace.start()
        self.addCleanup(replace.stop)
        self.info = dict(CFBundleIdentifier=release.BUNDLE, CFBundleShortVersionString="1.10.0",
                         CFBundleVersion="33", LSMinimumSystemVersion="14.0", SUPublicEDKey=key)
        self.current = ("1.9.9", "a" * 64)
        self.name = "Kiyi-1.10.0-arm64.zip"
        self.base = release.DOWNLOAD + "/v1.10.0/"
        self.metadata = dict(draft=False, prerelease=False, tag_name="v1.10.0", published_at="2026-12-30")
        self.package()

    def openssl(self, *args):
        return subprocess.check_output(["openssl", *args], cwd=self.root, stderr=subprocess.DEVNULL)

    def sign(self, data):
        (self.root / "message").write_bytes(data)
        return base64.b64encode(self.openssl("pkeyutl", "-sign", "-rawin", "-inkey",
                                              "test.key", "-in", "message")).decode()

    def package(self, channel=""):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            z.writestr("Kiyi.app/Contents/Info.plist", plistlib.dumps(self.info))
        archive = buf.getvalue()
        self.digest = sha256(archive).hexdigest()
        xml = f'''<rss xmlns:s="{release.NS[1:-1]}"><channel>
<s:bundleIdentifier>{release.BUNDLE}</s:bundleIdentifier><item>{channel}
<s:version>33</s:version><s:shortVersionString>1.10.0</s:shortVersionString>
<s:minimumSystemVersion>14.0</s:minimumSystemVersion><s:hardwareRequirements>arm64</s:hardwareRequirements>
<enclosure url="{self.base}{self.name}" length="{len(archive)}" s:edSignature="{self.sign(archive)}"/>
</item></channel></rss>'''.encode()
        trailer = f"<!-- sparkle-signatures: edSignature: {self.sign(xml)} length: {len(xml)} -->".encode()
        self.files = {self.name: archive, self.name + ".sha256": f"{self.digest}  {self.name}\n".encode(),
                      "appcast.xml": xml + trailer}
        self.refresh()

    def refresh(self):
        self.metadata["assets"] = [
            dict(name=k, state="uploaded", size=len(v), digest="sha256:" + sha256(v).hexdigest(),
                 browser_download_url=self.base + k) for k, v in self.files.items()]

    def check(self, current=None):
        return release.candidate(self.metadata, current or self.current,
                                 download=lambda url, size: self.files[url.split("/")[-1]])

    def test_upgrade_and_idempotence(self):
        new = self.check()
        self.assertEqual(new, ("1.10.0", self.digest))
        text = 'cask "kiyi" do\n  version "1.9.9"\n  sha256 "' + self.current[1] + '"\nend\n'
        result = update(text, *new)
        self.assertEqual(result, text.replace("1.9.9", new[0]).replace(self.current[1], new[1]))
        self.assertIsNone(self.check(release.pin(result)))
        with self.assertRaises(ValueError):
            update(result, *new)

    def test_unpublished_or_unsafe_versions(self):
        for values in [dict(draft=True), dict(prerelease=True), dict(published_at=None),
                       dict(tag_name="v1.10.0-rc1"), dict(tag_name="v1.10.0\ncommand")]:
            with self.subTest(values=values), patch.dict(self.metadata, values), self.assertRaises(ValueError):
                self.check()
        for version in ("2.0", "1.10", "1.10.0"):
            with self.assertRaises(ValueError):
                self.check((version, "a" * 64))

    def test_wrong_or_duplicate_asset(self):
        asset = self.metadata["assets"][0]
        with patch.dict(asset, browser_download_url="https://example.org/fake"), self.assertRaises(ValueError):
            self.check()
        self.metadata["assets"].append(asset)
        with self.assertRaises(ValueError):
            self.check()

    def test_digest_and_sidecar(self):
        self.files[self.name + ".sha256"] = b"wrong"
        with self.assertRaisesRegex(ValueError, "Download mismatch"):
            self.check()
        self.refresh()
        with self.assertRaisesRegex(ValueError, "sidecar"):
            self.check()

    def test_signed_feed_and_zip(self):
        for name in ("appcast.xml", self.name):
            with self.subTest(name=name):
                self.package()
                self.files[name] = b"!" + self.files[name][1:]
                h = sha256(self.files[self.name]).hexdigest()
                self.files[self.name + ".sha256"] = f"{h}  {self.name}\n".encode()
                self.refresh()
                with self.assertRaises(subprocess.CalledProcessError):
                    self.check()

    def test_signed_beta_and_inconsistent_bundle(self):
        self.package("<s:channel>beta</s:channel>")
        with self.assertRaisesRegex(ValueError, "channel"):
            self.check()
        self.info["CFBundleVersion"] = "32"
        self.package()
        with self.assertRaisesRegex(ValueError, "application"):
            self.check()

    def test_writer_rejects_invalid_data(self):
        text = release.CASK.read_text()
        for version, digest in [("999999999.0\nextra", self.digest), ("999999999.0", "0" * 63),
                                ("0.1", self.digest)]:
            with self.assertRaises(ValueError):
                update(text, version, digest)


if __name__ == "__main__":
    unittest.main()
