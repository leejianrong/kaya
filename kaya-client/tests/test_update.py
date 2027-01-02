"""`kaya update` and the update notice, with no network, clock or real executable.

Every test injects a ``Fetcher`` over a dict of URL -> bytes (or an exception), a ``Host`` pointing
at a temp directory, and a fake clock. The real ``fetch`` is covered only for its refusals, which
happen before any socket is opened.
"""

import hashlib
import json
import os
import stat

import pytest

from kaya_client import KayaError, TransportError, UsageError
from kaya_client.update import (
    ASSET_NAME,
    DOWNLOAD_URL,
    LATEST_API,
    SUMS_NAME,
    FetchStatus,
    Host,
    UpdateAvailable,
    checksum_for,
    fetch,
    notice_line,
    parse_version,
    self_update,
    update_notice,
)

NEW = b"#!/bin/sh\necho new\n"
OLD = b"#!/bin/sh\necho old\n"


def sums_for(data: bytes) -> bytes:
    return f"{hashlib.sha256(data).hexdigest()}  {ASSET_NAME}\n".encode()


class Fake:
    def __init__(self, routes: dict[str, bytes | Exception]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url: str, *, max_bytes: int, timeout: float) -> bytes:
        self.calls.append((url, timeout))
        answer = self.routes[url]
        if isinstance(answer, Exception):
            raise answer
        assert len(answer) <= max_bytes
        return answer


def release(tag: str = "v0.43.0", *, sums: bytes | Exception | None = None, asset=NEW) -> Fake:
    routes: dict[str, bytes | Exception] = {
        LATEST_API: json.dumps({"tag_name": tag}).encode(),
        DOWNLOAD_URL.format(tag=tag, name=ASSET_NAME): asset,
        DOWNLOAD_URL.format(tag=tag, name=SUMS_NAME): sums_for(NEW) if sums is None else sums,
    }
    return Fake(routes)


@pytest.fixture
def binary(tmp_path):
    path = tmp_path / "bin" / "kaya"
    path.parent.mkdir()
    path.write_bytes(OLD)
    path.chmod(0o755)
    return path


def frozen(path, **over) -> Host:
    return Host(
        **{"frozen": True, "platform": "linux", "machine": "x86_64", "executable": path, **over}
    )


def run(binary, fake, **kw):
    kw.setdefault("host", frozen(binary))
    kw.setdefault("release_build", True)
    return self_update("0.42.0", get=fake, **kw)


def leftovers(binary):
    return sorted(p.name for p in binary.parent.iterdir() if p.name != "kaya")


# ------------------------------------------------------------------ versions and checksums


def test_versions_compare_numerically_not_as_text() -> None:
    assert parse_version("v0.43.0") > parse_version("0.9.0")
    assert parse_version("v1.0.0") == (1, 0, 0)


@pytest.mark.parametrize("bad", ["", "latest", "v1.2", "1.2.3-rc1", "v1.2.3.4"])
def test_an_unrecognised_version_is_refused(bad: str) -> None:
    with pytest.raises(TransportError):
        parse_version(bad)


def test_checksum_is_read_by_name_and_validated() -> None:
    digest = "ab" * 32
    assert checksum_for(f"{'cd' * 32}  other\n{digest} *{ASSET_NAME}\n", ASSET_NAME) == digest
    with pytest.raises(UsageError):
        checksum_for("nothing here\n", ASSET_NAME)
    with pytest.raises(UsageError):
        checksum_for(f"nothex  {ASSET_NAME}\n", ASSET_NAME)


# ------------------------------------------------------------------ the update itself


def test_update_replaces_the_binary_atomically_and_leaves_nothing(binary) -> None:
    payload = run(binary, release())

    assert binary.read_bytes() == NEW
    assert stat.S_IMODE(binary.stat().st_mode) == 0o755
    assert leftovers(binary) == []
    assert dict(payload.records[0]) == {
        "status": "updated",
        "current": "0.42.0",
        "latest": "0.43.0",
    }


def test_already_current_touches_nothing_and_downloads_nothing(binary) -> None:
    fake = release("v0.42.0")

    payload = run(binary, fake)

    assert dict(payload.records[0])["status"] == "current"
    assert binary.read_bytes() == OLD
    assert [url for url, _ in fake.calls] == [LATEST_API]


def test_a_newer_local_build_is_not_downgraded(binary) -> None:
    assert dict(run(binary, release("v0.41.0")).records[0])["status"] == "current"
    assert binary.read_bytes() == OLD


def test_a_checksum_mismatch_changes_nothing(binary) -> None:
    with pytest.raises(KayaError, match="does not match"):
        run(binary, release(asset=b"tampered"))

    assert binary.read_bytes() == OLD
    assert leftovers(binary) == []


def test_a_release_without_sha256sums_is_refused_never_installed(binary) -> None:
    with pytest.raises(UsageError, match="SHA256SUMS") as refused:
        run(binary, release(sums=FetchStatus(404)))

    assert "unverified" in str(refused.value)
    assert binary.read_bytes() == OLD
    assert leftovers(binary) == []


def test_a_sums_file_without_our_asset_is_refused(binary) -> None:
    with pytest.raises(UsageError):
        run(binary, release(sums=b"%s  something-else\n" % (b"ab" * 32)))
    assert binary.read_bytes() == OLD


def test_a_failed_write_removes_the_temp_file(binary, monkeypatch) -> None:
    def boom(*_a):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)

    with pytest.raises(OSError):
        run(binary, release())

    assert binary.read_bytes() == OLD
    assert leftovers(binary) == []


def test_a_server_error_downloading_is_a_runtime_failure(binary) -> None:
    fake = release()
    fake.routes[DOWNLOAD_URL.format(tag="v0.43.0", name=ASSET_NAME)] = FetchStatus(503)
    with pytest.raises(TransportError):
        run(binary, fake)
    assert binary.read_bytes() == OLD


# ------------------------------------------------------------------ refusals


def test_a_refusal_happens_before_any_network(binary) -> None:
    fake = release()
    with pytest.raises(UsageError):
        run(binary, fake, host=frozen(binary, frozen=False))
    assert fake.calls == []


def test_a_non_frozen_build_is_pointed_at_uv(binary) -> None:
    with pytest.raises(UsageError, match="uv tool upgrade"):
        run(binary, release(), host=frozen(binary, frozen=False))
    with pytest.raises(UsageError, match="uv tool upgrade"):
        run(binary, release(), release_build=False)  # a source checkout, even if frozen


@pytest.mark.parametrize(("platform", "machine"), [("darwin", "arm64"), ("linux", "aarch64")])
def test_other_platforms_are_refused(binary, platform, machine) -> None:
    with pytest.raises(UsageError, match="Linux x86_64"):
        run(binary, release(), host=frozen(binary, platform=platform, machine=machine))


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_an_unwritable_directory_is_refused(binary) -> None:
    binary.parent.chmod(0o555)
    try:
        with pytest.raises(UsageError, match="not writable"):
            run(binary, release())
    finally:
        binary.parent.chmod(0o755)


def test_the_real_fetcher_refuses_plain_http_before_any_socket() -> None:
    with pytest.raises(TransportError, match="HTTPS"):
        fetch("http://example.com/x", max_bytes=10, timeout=1)


# ------------------------------------------------------------------ --check


def test_check_behind_raises_update_available(binary) -> None:
    with pytest.raises(UpdateAvailable) as behind:
        run(binary, release(), check=True)

    assert behind.value.code == "update_available"
    assert "0.43.0" in str(behind.value)
    assert binary.read_bytes() == OLD


def test_check_works_from_anywhere_and_current_is_clean(binary) -> None:
    payload = run(binary, release("v0.42.0"), check=True, host=frozen(binary, frozen=False))
    assert dict(payload.records[0])["status"] == "current"


# ------------------------------------------------------------------ the notice


class Clock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def env(tmp_path):
    return {"XDG_CONFIG_HOME": str(tmp_path / "cfg")}


def notice(env, fake, clock, **kw):
    kw = {"interactive": True, "release_build": True, **kw}
    return update_notice("0.42.0", env=env, get=fake, now=clock, **kw)


def test_notice_says_so_when_behind_and_caches_for_a_day(env) -> None:
    fake, clock = release(), Clock()

    assert notice(env, fake, clock) == notice_line("0.43.0")
    assert len(fake.calls) == 1 and fake.calls[0][1] == 2.0

    clock.t += 3600
    assert notice(env, fake, clock) == notice_line("0.43.0")
    assert len(fake.calls) == 1  # served from the cache

    clock.t += 24 * 3600
    assert notice(env, fake, clock) == notice_line("0.43.0")
    assert len(fake.calls) == 2


def test_notice_is_silent_when_current(env) -> None:
    assert notice(env, release("v0.42.0"), Clock()) is None


def test_the_cache_is_a_merge_that_keeps_other_keys(env, tmp_path) -> None:
    from kaya_client import config_path

    path = config_path(env)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"api_url": "https://x", "note_to_self": 1}))

    notice(env, release(), Clock())

    saved = json.loads(path.read_text())
    assert saved["api_url"] == "https://x" and saved["note_to_self"] == 1
    assert saved["update_check_cache"]["latest"] == "0.43.0"


def test_failure_is_silent_and_is_not_retried_for_a_day(env) -> None:
    fake = Fake({LATEST_API: TransportError("offline")})
    clock = Clock()

    assert notice(env, fake, clock) is None
    assert notice(env, fake, clock) is None
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "kw",
    [{"interactive": False}, {"release_build": False}],
)
def test_no_lookup_unless_a_person_on_a_release_build(env, kw) -> None:
    fake = release()
    assert notice(env, fake, Clock(), **kw) is None
    assert fake.calls == []


def test_the_environment_switch_disables_it(env) -> None:
    fake = release()
    assert notice({**env, "KAYA_NO_UPDATE_CHECK": "1"}, fake, Clock()) is None
    assert fake.calls == []


def test_the_config_switch_disables_it(env) -> None:
    from kaya_client import config_path

    path = config_path(env)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"update_check": False}))
    fake = release()

    assert notice(env, fake, Clock()) is None
    assert fake.calls == []


def test_a_malformed_config_file_is_silent_not_fatal(env) -> None:
    from kaya_client import config_path

    path = config_path(env)
    path.parent.mkdir(parents=True)
    path.write_text("{nope")

    assert notice(env, release(), Clock()) is None
