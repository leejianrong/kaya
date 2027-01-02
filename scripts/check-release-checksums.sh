#!/usr/bin/env bash
# A release without a matching SHA256SUMS does not ship. `kaya update` and scripts/install.sh both
# refuse to install anything they cannot verify, so an asset published without one is a release
# nobody can install.
#
#   scripts/check-release-checksums.sh <dir>
#
# <dir> holds `kaya-linux-x86_64` and `SHA256SUMS`. Fails unless the sums file exists, lists the
# asset by name in `<hex>  <name>` form, and `sha256sum -c` agrees with the bytes on disk.
set -uo pipefail

dir=${1:-}
if [ -z "$dir" ] || [ ! -d "$dir" ]; then
  printf 'usage: %s <dir>\n' "$0" >&2
  exit 2
fi

asset=kaya-linux-x86_64
if [ ! -f "$dir/SHA256SUMS" ]; then
  printf '✗ %s/SHA256SUMS is missing; the release would be uninstallable by `kaya update`\n' "$dir" >&2
  exit 1
fi
if ! grep -qE "^[0-9a-f]{64}  ${asset}\$" "$dir/SHA256SUMS"; then
  printf '✗ SHA256SUMS has no "<sha256>  %s" line\n' "$asset" >&2
  exit 1
fi
if ! (cd "$dir" && sha256sum --check --strict --quiet SHA256SUMS) >/dev/null 2>&1; then
  printf '✗ SHA256SUMS does not match the bytes of %s\n' "$asset" >&2
  exit 1
fi
printf '✓ SHA256SUMS verifies %s\n' "$asset"
