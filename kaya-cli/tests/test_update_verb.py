"""`kaya update` and the bare-`kaya` notice, wired to argv. The logic is `kaya-client`'s and is
tested there (`test_update.py`); this file proves the seams: the verb, the exit code, and that the
notice appears in exactly one place and in no machine format.
"""

import pytest
from conftest import NOTES
from kaya_client import Payload, UpdateAvailable

from kaya_cli import __main__ as entry
from kaya_cli import verbs
from kaya_cli.__main__ import main

NOTICE = "update available: 9.9.9 (run `kaya update`)"


def test_update_from_a_source_checkout_is_a_usage_error_with_guidance(capsys) -> None:
    """Not frozen under pytest, so this is the real refusal path with no network at all."""
    code = main(["update"])

    assert code == 2
    assert "uv tool upgrade" in capsys.readouterr().out


def test_update_check_behind_exits_seven(monkeypatch, capsys) -> None:
    def behind(current, *, check):
        assert check is True
        raise UpdateAvailable("kaya 0.1.0 is behind 0.2.0 (run `kaya update`)")

    monkeypatch.setattr(verbs, "self_update", behind)

    assert main(["update", "--check"]) == 7
    assert "update_available" in capsys.readouterr().out


def test_update_prints_the_result_and_exits_zero(monkeypatch, capsys) -> None:
    result = Payload.entity(
        noun="update",
        envelope_key="update",
        record={"status": "current", "current": "1.0.0", "latest": "1.0.0"},
        columns=("status", "current", "latest"),
    )
    monkeypatch.setattr(verbs, "self_update", lambda current, *, check: result)

    assert main(["update"]) == 0
    assert "current" in capsys.readouterr().out


# ------------------------------------------------------------------- the notice


@pytest.fixture
def noticing(monkeypatch):
    monkeypatch.setattr(entry, "update_notice_line", lambda: NOTICE)


def test_bare_kaya_human_shows_one_notice_line_under_the_banner(
    capsys, answering, noticing
) -> None:
    answering(200, NOTES)

    main([])

    out = capsys.readouterr().out
    assert out.count(NOTICE) == 1
    banner, _, _rows = out.partition("\n\n")
    assert banner.splitlines()[-1] == NOTICE
    assert len(banner.splitlines()) == 4


@pytest.mark.parametrize("fmt", ["json", "toon"])
def test_machine_formats_never_carry_the_notice(capsys, answering, noticing, fmt) -> None:
    answering(200, NOTES)

    main(["--format", fmt])

    assert NOTICE not in capsys.readouterr().out


def test_other_verbs_and_version_never_carry_the_notice(capsys, answering, noticing) -> None:
    answering(200, NOTES)

    main(["note", "list"])
    main(["--version"])

    assert NOTICE not in capsys.readouterr().out


def test_the_notice_needs_a_tty_and_a_release_build(monkeypatch) -> None:
    seen = {}

    def spy(current, *, interactive, release_build):
        seen.update(interactive=interactive, release_build=release_build)

    monkeypatch.setattr(entry, "update_notice", spy)
    monkeypatch.setattr(entry.sys.stdout, "isatty", lambda: False, raising=False)

    entry.update_notice_line()

    assert seen["interactive"] is False
