"""Apply only verified version and checksum values. No downloads in the writer."""
import os
import re

from release import CASK, VERSION, order, pin, require


def update(text, version, digest):
    old, previous = pin(text)
    require(re.fullmatch(VERSION, version) and order(version) > order(old), "Expected a newer version")
    require(re.fullmatch("[a-f0-9]{64}", digest) and digest != previous, "Expected a new SHA-256")
    text = re.sub(r'^  version "[^"]+"$', f'  version "{version}"', text, flags=re.M)
    text = re.sub(r'^  sha256 "[a-f0-9]{64}"$', f'  sha256 "{digest}"', text, flags=re.M)
    require(pin(text) == (version, digest), "Invalid cask after update")
    return text


if __name__ == "__main__":
    CASK.write_text(update(CASK.read_text(), os.environ["VERSION"], os.environ["DIGEST"]))
