#!/bin/sh
# Install or update the `kaya` release binary, verified against the release's SHA256SUMS.
#
#   curl -fsSL https://raw.githubusercontent.com/leejianrong/kaya/main/scripts/install.sh | sh
#
# This is the way to get from a release that predates `kaya update` (0.29.0) to one that has it, and
# a fresh install. It refuses, and installs nothing, when the platform is not Linux x86_64 or the
# release has no SHA256SUMS or the sum does not match. There is no way to skip verification.
#
# Variables (all optional):
#   KAYA_INSTALL_DIR   where `kaya` goes (default: $HOME/.local/bin)
#   KAYA_RELEASE_URL   a directory URL holding kaya-linux-x86_64 and SHA256SUMS
#                      (default: the latest GitHub release). Tests point this at file://.
#   KAYA_INSTALL_OS / KAYA_INSTALL_ARCH   override `uname -s` / `uname -m` (tests only)
set -eu

asset=kaya-linux-x86_64
base=${KAYA_RELEASE_URL:-https://github.com/leejianrong/kaya/releases/latest/download}
dir=${KAYA_INSTALL_DIR:-${HOME:?HOME is not set}/.local/bin}
os=${KAYA_INSTALL_OS:-$(uname -s)}
arch=${KAYA_INSTALL_ARCH:-$(uname -m)}

die() {
  printf 'kaya install: %s\n' "$*" >&2
  exit 1
}

if [ "$os" != Linux ] || { [ "$arch" != x86_64 ] && [ "$arch" != amd64 ]; }; then
  die "release binaries exist for Linux x86_64 only, not $os $arch.
Install with: uv tool install \"git+https://github.com/leejianrong/kaya.git#subdirectory=kaya-cli\""
fi

command -v curl >/dev/null 2>&1 || die "curl is required"
command -v sha256sum >/dev/null 2>&1 || die "sha256sum is required"

work=$(mktemp -d) || die "could not create a temporary directory"
# The work dir is removed on every exit; the staged file in $dir is removed by its own trap line.
staged=
trap 'rm -rf "$work"; [ -z "$staged" ] || rm -f "$staged"' EXIT INT TERM

curl -fsSL --proto '=https,file' -o "$work/SHA256SUMS" "$base/SHA256SUMS" ||
  die "could not fetch $base/SHA256SUMS. A release without SHA256SUMS cannot be verified, and kaya never installs an unverified binary."
curl -fsSL --proto '=https,file' -o "$work/$asset" "$base/$asset" ||
  die "could not fetch $base/$asset"

expected=$(awk -v name="$asset" '($2 == name || $2 == "*" name) { print $1; exit }' "$work/SHA256SUMS")
[ -n "$expected" ] || die "SHA256SUMS has no entry for $asset; nothing was installed"
actual=$(sha256sum "$work/$asset" | awk '{ print $1 }')
[ "$expected" = "$actual" ] || die "checksum mismatch for $asset; nothing was installed"

mkdir -p "$dir" || die "could not create $dir"
staged="$dir/.kaya.new.$$"
cp "$work/$asset" "$staged" || die "could not write into $dir"
chmod 755 "$staged"
mv -f "$staged" "$dir/kaya"
staged=

printf 'installed %s\n' "$dir/kaya"
"$dir/kaya" --version
case ":$PATH:" in
  *":$dir:"*) ;;
  *) printf 'note: %s is not on your PATH\n' "$dir" ;;
esac
