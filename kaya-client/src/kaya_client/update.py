"""`kaya update`, and the one-line "you are behind" notice (KAY-E28).

Everything with a decision in it lives here and takes its world as arguments, so no test touches
the network, the clock or the real executable: a ``Fetcher`` (HTTP GET, bytes back), a ``Host``
(frozen? which platform? where is the binary?) and ``now``.

### The rules, and why

- **Verification is never optional.** The release publishes ``SHA256SUMS`` beside the asset. A
  release without it (every release before the one that introduced it) is *refused*, not installed
  unverified, and there is deliberately no flag to skip the check.
- **Only a frozen release binary updates itself.** A source checkout or a ``uv tool`` install has
  no single file to swap, and overwriting a python interpreter's neighbour would be vandalism;
  those users are told to use ``uv tool upgrade``.
- **Atomic, and nothing left behind.** The new bytes go to a temp file in the *same directory* as
  the running binary (so ``os.replace`` is a rename, never a cross-device copy), get their mode,
  and replace the old file in one step. Any failure removes the temp file; the old binary is
  untouched until the very last call.
- **HTTPS only**, redirects followed (each hop must stay HTTPS), a timeout and a size ceiling on
  every download. No credential is ever sent or logged.
- **``--version`` stays offline** (ADR 0007). The notice below is a separate, cached, TTY-only
  thing that a bare ``kaya`` prints, and it is silent on every failure.
"""

import contextlib
import hashlib
import json
import os
import platform as platform_module
import re
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

import httpx

from kaya_client.config import read_settings_file, store_raw_setting
from kaya_client.errors import KayaError, TransportError, UsageError
from kaya_client.payloads import Payload
from kaya_client.provenance import build_sha

REPOSITORY = "leejianrong/kaya"
LATEST_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOAD_URL = f"https://github.com/{REPOSITORY}/releases/download/{{tag}}/{{name}}"
ASSET_NAME = "kaya-linux-x86_64"
SUMS_NAME = "SHA256SUMS"

MAX_API_BYTES = 1024 * 1024
MAX_SUMS_BYTES = 64 * 1024
MAX_ASSET_BYTES = 200 * 1024 * 1024
DOWNLOAD_TIMEOUT = 60.0
CHECK_TIMEOUT = 2.0
CHECK_INTERVAL_SECONDS = 24 * 60 * 60

NO_CHECK_ENV = "KAYA_NO_UPDATE_CHECK"
NO_CHECK_SETTING = "update_check"
CACHE_SETTING = "update_check_cache"

UPDATE_NOUN = "update"
UPDATE_COLUMNS = ("status", "current", "latest")

UV_HINT = (
    "this is not a standalone release binary, so `kaya update` cannot replace it. "
    "Upgrade the way you installed it, e.g. `uv tool upgrade kaya-cli`"
)

_TAG = re.compile(r"\Av?(\d+)\.(\d+)\.(\d+)\Z")

Version = tuple[int, int, int]


class UpdateAvailable(KayaError):
    """`kaya update --check` and a newer release exists. Not a failure of kaya: the exit code is
    what a script branches on (`7`, add-only in `kaya-cli/failures.py`)."""

    code: ClassVar[str] = "update_available"


class FetchStatus(Exception):
    """An HTTP status the fetcher did not treat as success. The updater decides what it means."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


class Fetcher(Protocol):
    def __call__(self, url: str, *, max_bytes: int, timeout: float) -> bytes: ...


def fetch(url: str, *, max_bytes: int, timeout: float) -> bytes:
    """The real fetcher: HTTPS only (every redirect hop too), bounded in time and size."""
    if not url.startswith("https://"):
        raise TransportError(f"refusing a non-HTTPS download: {url}")
    chunks: list[bytes] = []
    size = 0
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=timeout) as response:
            for hop in (*response.history, response):
                if hop.url.scheme != "https":
                    raise TransportError("refusing a redirect to a non-HTTPS URL")
            if response.status_code >= 400:
                raise FetchStatus(response.status_code)
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise TransportError(
                        f"download from {response.url.host} is over the size limit"
                    )
                chunks.append(chunk)
    except httpx.HTTPError as exc:
        raise TransportError(f"could not download {url}: {exc}") from None
    return b"".join(chunks)


@dataclass(frozen=True)
class Host:
    """The facts about this process that decide whether it can replace itself."""

    frozen: bool
    platform: str
    machine: str
    executable: Path

    @classmethod
    def current(cls) -> "Host":
        return cls(
            frozen=bool(getattr(sys, "frozen", False)),
            platform=sys.platform,
            machine=platform_module.machine(),
            executable=Path(sys.executable),
        )


@dataclass(frozen=True)
class Release:
    tag: str
    version: Version


def parse_version(text: str) -> Version:
    match = _TAG.fullmatch(text.strip())
    if match is None:
        raise TransportError(f"unrecognised release version {text!r}")
    return (int(match[1]), int(match[2]), int(match[3]))


def show(version: Version) -> str:
    return ".".join(map(str, version))


def latest_release(get: Fetcher = fetch, *, timeout: float = DOWNLOAD_TIMEOUT) -> Release:
    """The newest published release, from the GitHub API."""
    try:
        body = json.loads(get(LATEST_API, max_bytes=MAX_API_BYTES, timeout=timeout))
        tag = body["tag_name"]
    except FetchStatus as exc:
        raise TransportError(f"GitHub answered HTTP {exc.status} for the latest release") from None
    except (ValueError, KeyError, TypeError):
        raise TransportError("GitHub's latest-release answer was not understood") from None
    if not isinstance(tag, str):
        raise TransportError("GitHub's latest-release answer was not understood")
    return Release(tag=tag, version=parse_version(tag))


def checksum_for(sums: str, name: str) -> str:
    """The hex digest ``SHA256SUMS`` lists for ``name`` (``<hex>  <name>``)."""
    for line in sums.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            digest = parts[0].lower()
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                return digest
    raise UsageError(f"{SUMS_NAME} has no valid entry for {name}; nothing was changed")


def _refuse_unsupported(host: Host, *, release_build: bool) -> None:
    if not host.frozen or not release_build:
        raise UsageError(UV_HINT, arg=UPDATE_NOUN)
    if host.platform != "linux" or host.machine not in ("x86_64", "AMD64"):
        raise UsageError(
            f"release binaries exist for Linux x86_64 only, not {host.platform} {host.machine}. "
            "Install with `uv tool install` and upgrade with `uv tool upgrade kaya-cli`",
            arg=UPDATE_NOUN,
        )
    directory = host.executable.parent
    if not os.access(directory, os.W_OK):
        raise UsageError(
            f"{directory} is not writable by you, so {host.executable.name} cannot be replaced "
            "there. Re-install into a directory you own (see the install script)",
            arg=str(directory),
        )


def _result(status: str, current: Version, latest: Version) -> Payload:
    return Payload.entity(
        noun=UPDATE_NOUN,
        envelope_key=UPDATE_NOUN,
        record={"status": status, "current": show(current), "latest": show(latest)},
        columns=UPDATE_COLUMNS,
    )


def self_update(
    current: str,
    *,
    check: bool = False,
    host: Host | None = None,
    release_build: bool | None = None,
    get: Fetcher = fetch,
) -> Payload:
    """`kaya update [--check]`. See the module docstring for the rules; every refusal is a
    ``UsageError`` (exit 2) that says what to do instead, and a download that fails verification is
    a runtime failure that leaves the running binary exactly as it was."""
    host = host or Host.current()
    if release_build is None:
        release_build = build_sha() is not None

    if not check:
        _refuse_unsupported(host, release_build=release_build)  # before any network

    have = parse_version(current)
    release = latest_release(get)
    if release.version <= have:
        return _result("current", have, release.version)

    if check:
        raise UpdateAvailable(
            f"kaya {show(have)} is behind {show(release.version)} (run `kaya update`)",
            arg=show(release.version),
        )

    try:
        sums = get(
            DOWNLOAD_URL.format(tag=release.tag, name=SUMS_NAME),
            max_bytes=MAX_SUMS_BYTES,
            timeout=DOWNLOAD_TIMEOUT,
        ).decode("utf-8", "replace")
    except FetchStatus as exc:
        if exc.status == 404:
            raise UsageError(
                f"release {release.tag} has no {SUMS_NAME}, and kaya never installs an unverified "
                "binary. Nothing was changed",
                arg=SUMS_NAME,
            ) from None
        raise TransportError(f"could not fetch {SUMS_NAME}: HTTP {exc.status}") from None
    expected = checksum_for(sums, ASSET_NAME)

    try:
        data = get(
            DOWNLOAD_URL.format(tag=release.tag, name=ASSET_NAME),
            max_bytes=MAX_ASSET_BYTES,
            timeout=DOWNLOAD_TIMEOUT,
        )
    except FetchStatus as exc:
        raise TransportError(f"could not fetch {ASSET_NAME}: HTTP {exc.status}") from None
    if hashlib.sha256(data).hexdigest() != expected:
        raise KayaError(
            f"the downloaded {ASSET_NAME} does not match {SUMS_NAME}; nothing was changed",
            arg=ASSET_NAME,
        )

    _replace(host.executable, data)
    return _result("updated", have, release.version)


def _replace(target: Path, data: bytes) -> None:
    descriptor, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".new", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        temporary.chmod(0o755)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# ------------------------------------------------------------------- the "you are behind" notice


def notice_line(latest: str) -> str:
    return f"update available: {latest} (run `kaya update`)"


def update_notice(
    current: str,
    *,
    env: Mapping[str, str] | None = None,
    interactive: bool,
    release_build: bool,
    get: Fetcher = fetch,
    now: Callable[[], float] = time.time,
) -> str | None:
    """One line saying a newer release exists, or ``None``. **Never raises and never blocks more
    than ``CHECK_TIMEOUT``.** Asks GitHub at most once per 24 hours (the answer, or the attempt, is
    cached in the config file), and only for a release build talking to a person at a terminal."""
    env = os.environ if env is None else env
    if not (interactive and release_build) or env.get(NO_CHECK_ENV) == "1":
        return None
    try:
        settings = read_settings_file(env)
        if settings.get(NO_CHECK_SETTING) is False:
            return None
        cache = settings.get(CACHE_SETTING)
        cache = cache if isinstance(cache, dict) else {}
        latest = cache.get("latest") if isinstance(cache.get("latest"), str) else None
        checked = cache.get("checked_at")
        stamp = now()
        fresh = isinstance(checked, (int, float)) and 0 <= stamp - checked < CHECK_INTERVAL_SECONDS
        if not fresh:
            # offline or rate limited: remember that we tried, keep any older answer
            with contextlib.suppress(Exception):
                latest = show(latest_release(get, timeout=CHECK_TIMEOUT).version)
            store_raw_setting(CACHE_SETTING, {"checked_at": stamp, "latest": latest}, env)
        if latest and parse_version(latest) > parse_version(current):
            return notice_line(latest)
    except Exception:
        return None
    return None
