# Kıyı for Homebrew

Install [Kıyı](https://kiyi.dev/), a macOS menu bar app that routes new Discord sessions through a local proxy. This tap is maintained by the [Kıyı project](https://github.com/4Noyis/kiyi).

## Install

Requires an Apple silicon Mac running macOS 14 or later and [Homebrew](https://brew.sh/). For automatic Discord detection, keep the stable Discord app in `/Applications/Discord.app`.

If you already installed Kıyı from a ZIP, you can keep using its built-in updater. Avoid installing a second copy.

With Homebrew 7, add the tap, [review the cask](Casks/kiyi.rb), then grant trust to that cask and install it.

```sh
brew tap 4noyis/tap
brew trust --cask 4noyis/tap/kiyi
brew install --cask 4noyis/tap/kiyi
```

The cask checks the SHA-256 of the [published ZIP](https://github.com/4Noyis/kiyi/releases/latest) and installs `Kiyi.app`. Open Kıyı from Applications, wait for **Proxy on**, then open Discord normally. Finish any call before restarting Discord.

## Update

Kıyı supports in-app updates. To update a Homebrew installation from the terminal, quit Discord and Kıyı first.

```sh
brew update
brew upgrade --cask --greedy 4noyis/tap/kiyi
```

## Uninstall

Quit Discord and Kıyı, then run the following command. Your Kıyı preferences are preserved.

```sh
brew uninstall --cask 4noyis/tap/kiyi
```

## Help

See the [installation guide](https://kiyi.dev/docs#install) and [release history](https://kiyi.dev/docs#releases). Please [report security concerns privately](https://github.com/4Noyis/kiyi/security/advisories/new).

## How the cask stays current

[Sync stable Kıyı release](https://github.com/4Noyis/homebrew-tap/actions/workflows/sync.yml) checks the latest public release of [4Noyis/kiyi](https://github.com/4Noyis/kiyi/releases/latest) hourly at minute 23. A maintainer can also run it manually from the Actions tab to recheck the current package.

The read-only job checks the release assets, SHA-256 sidecar, signed Sparkle feed, ZIP signature and app metadata. It rejects downgrades, reissued files under the same version and incompatible packages. The write job runs only for a verified newer version and commits the version and checksum to this tap. A change to the signing key, minimum macOS version or architecture requires manual review.

GitHub may pause [scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) after 60 days without repository activity. If paused, re-enable the workflow in Actions and run it once.

To test locally with Python 3 and OpenSSL 3, run `python3 scripts/test_release.py`. To verify the latest public files without editing the cask, run `python3 scripts/release.py --verify-current`.
