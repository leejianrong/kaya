<!--
title: "Installing and updating"
description: Install the release binary, update it with kaya update, and how the checksum and the update notice work.
-->

# Installing and updating

The release binary is one file, `kaya-linux-x86_64` (Linux x86_64, glibc 2.28 or newer). Each
release also carries `SHA256SUMS` and `install.sh`.

## Install or update with one line

```bash
curl -fsSL https://raw.githubusercontent.com/leejianrong/kaya/main/scripts/install.sh | sh
```

It downloads the latest release and its `SHA256SUMS` to a temporary directory, checks the sum,
and moves the binary into `${KAYA_INSTALL_DIR:-$HOME/.local/bin}/kaya` in one atomic rename. It
prints `kaya --version` when done. On anything but Linux x86_64 it installs nothing and prints the
`uv tool install` line instead. The same line is how you get from a release older than 0.43.0,
which has no `kaya update`.

## Update with `kaya update`

```bash
kaya update            # download the latest release, verify it, replace this binary
kaya update --check    # only report current vs latest
```

`update` fetches `kaya-linux-x86_64` and `SHA256SUMS` from the latest GitHub release over HTTPS,
compares the SHA-256, writes the new binary beside the running one and renames it into place.
On any failure the old binary is untouched and no temporary file is left behind.

`--check` exits `0` when you are current and `7` (`update_available`) when a newer release exists,
so a script can branch on it. It changes nothing.

`kaya update` refuses, with exit `2` and a message saying what to do instead, when:

- this is not a standalone release binary (a source checkout or `uv tool install`): use
  `uv tool upgrade kaya-cli`;
- the platform is not Linux x86_64;
- the directory holding the binary is not writable by you;
- the release has no `SHA256SUMS` (every release before 0.43.0). There is deliberately no flag to
  skip verification.

## The update notice

A bare `kaya` on a release build prints one extra line under its banner when a newer release
exists:

```console
update available: 0.44.0 (run `kaya update`)
```

It is shown only when stdout is a terminal and the format is `human`, so `--format json|toon` and
piped output are unchanged. `kaya --version` never touches the network. The lookup runs at most
once every 24 hours with a 2 second timeout, the answer is cached in the
[config file](configure.md) under `update_check_cache`, and any failure is silent.

Turn it off with `KAYA_NO_UPDATE_CHECK=1`, or by setting `"update_check": false` in the config
file. The MCP server never checks.

## Verify by hand

```bash
sha256sum -c SHA256SUMS    # in the folder you downloaded both files into
```
