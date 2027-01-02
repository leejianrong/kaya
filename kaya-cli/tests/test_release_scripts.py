"""`scripts/install.sh`, the release checksum guard, and the release workflow's wiring.

No network: the install script is pointed at a directory of fake release files through
`KAYA_RELEASE_URL=file://...`, which is the seam the script documents for exactly this.
"""

import hashlib
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "scripts" / "install.sh"
GUARD = ROOT / "scripts" / "check-release-checksums.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
ASSET = "kaya-linux-x86_64"
FAKE_BINARY = b"#!/bin/sh\necho 'kaya 9.9.9 (abc1234)'\n"

pytestmark = pytest.mark.skipif(
    not (shutil.which("curl") and shutil.which("sha256sum") and shutil.which("bash")),
    reason="needs curl, sha256sum and bash",
)


def release_dir(tmp_path: Path, *, sums: str | None = "good", data: bytes = FAKE_BINARY) -> Path:
    release = tmp_path / "release"
    release.mkdir()
    (release / ASSET).write_bytes(data)
    if sums == "good":
        digest = hashlib.sha256(FAKE_BINARY).hexdigest()
        (release / "SHA256SUMS").write_text(f"{digest}  {ASSET}\n")
    elif sums is not None:
        (release / "SHA256SUMS").write_text(sums)
    return release


def install(tmp_path: Path, release: Path, **env: str) -> tuple[subprocess.CompletedProcess, Path]:
    target = tmp_path / "bin"
    result = subprocess.run(
        ["sh", str(INSTALL)],
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
            "KAYA_INSTALL_DIR": str(target),
            "KAYA_RELEASE_URL": f"file://{release}",
            **env,
        },
        capture_output=True,
        text=True,
    )
    return result, target


def test_install_verifies_installs_atomically_and_prints_the_version(tmp_path) -> None:
    result, target = install(tmp_path, release_dir(tmp_path))

    assert result.returncode == 0, result.stderr
    assert "kaya 9.9.9 (abc1234)" in result.stdout
    installed = target / "kaya"
    assert installed.read_bytes() == FAKE_BINARY
    assert installed.stat().st_mode & stat.S_IXUSR
    assert [p.name for p in target.iterdir()] == ["kaya"]  # no staged file left


def test_install_replaces_an_existing_binary(tmp_path) -> None:
    target = tmp_path / "bin"
    target.mkdir()
    (target / "kaya").write_text("old")

    result, _ = install(tmp_path, release_dir(tmp_path))

    assert result.returncode == 0, result.stderr
    assert (target / "kaya").read_bytes() == FAKE_BINARY


@pytest.mark.parametrize(
    ("sums", "message"),
    [
        (None, "SHA256SUMS"),
        ("0" * 64 + f"  {ASSET}\n", "mismatch"),
        ("", "no entry"),
    ],
)
def test_install_refuses_without_a_matching_sum_and_leaves_nothing(tmp_path, sums, message) -> None:
    result, target = install(tmp_path, release_dir(tmp_path, sums=sums))

    assert result.returncode != 0
    assert message in result.stderr
    assert not (target / "kaya").exists()
    assert not target.exists() or list(target.iterdir()) == []


@pytest.mark.parametrize("env", [{"KAYA_INSTALL_OS": "Darwin"}, {"KAYA_INSTALL_ARCH": "aarch64"}])
def test_install_refuses_other_platforms_with_the_uv_line(tmp_path, env) -> None:
    result, target = install(tmp_path, release_dir(tmp_path), **env)

    assert result.returncode != 0
    assert "uv tool install" in result.stderr
    assert not target.exists()


def test_the_guard_passes_a_consistent_release(tmp_path) -> None:
    release = release_dir(tmp_path)

    done = subprocess.run([str(GUARD), str(release)], capture_output=True, text=True)

    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("sums", [None, "", "0" * 64 + f"  {ASSET}\n", f"nothex  {ASSET}\n"])
def test_the_guard_fails_a_missing_or_wrong_sum(tmp_path, sums) -> None:
    release = release_dir(tmp_path, sums=sums)

    done = subprocess.run([str(GUARD), str(release)], capture_output=True, text=True)

    assert done.returncode == 1
    assert "✗" in done.stderr


def test_the_publish_job_generates_guards_and_attaches_the_sums_and_script() -> None:
    """The workflow only runs for a tag, so this pins its wiring: the sums are written, the guard
    runs before `gh release create`, both files are attached, the write token stays in one job."""
    text = WORKFLOW.read_text()
    publish = text[text.index("  publish:") : text.index("  deploy-fly:")]

    assert "sha256sum kaya-linux-x86_64 > SHA256SUMS" in publish
    assert publish.index("scripts/check-release-checksums.sh dist") < publish.index(
        "gh release create"
    )
    assert "dist/SHA256SUMS" in publish and "dist/install.sh" in publish
    assert "kaya update" in publish and "scripts/install.sh" in publish
    assert text.count("\n      contents: write\n") == 1
