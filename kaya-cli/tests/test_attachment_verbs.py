"""`attach`, `attachments`, `attachment-get`, `attachment-delete` end to end (KAY-229)."""

import httpx

from kaya_cli.__main__ import main

ROW = {
    "id": 7,
    "filename": "plan.pdf",
    "content_type": "application/pdf",
    "size_bytes": 8,
    "created_at": "2026-12-30T00:00:00Z",
    "markdown": "[plan.pdf](/api/v1/notes/NOTE-1/attachments/7)",
}


def test_attach_uploads_and_prints_the_markdown(capsys, answering, tmp_path) -> None:
    source = tmp_path / "plan.pdf"
    source.write_bytes(b"%PDF-1.7")
    seen = answering(201, ROW)

    assert main(["attach", "NOTE-1", str(source)]) == 0
    assert (seen[0].method, seen[0].url.path) == ("POST", "/api/v1/notes/NOTE-1/attachments")
    assert "/api/v1/notes/NOTE-1/attachments/7" in capsys.readouterr().out


def test_attach_a_missing_file_is_a_usage_error(capsys, answering, tmp_path) -> None:
    answering(201, ROW)
    assert main(["attach", "NOTE-1", str(tmp_path / "nope.png")]) == 2
    assert capsys.readouterr().out.startswith("error\tusage\t")


def test_attach_refused_for_a_viewer_is_exit_four(answering, tmp_path) -> None:
    source = tmp_path / "a.png"
    source.write_bytes(b"x")
    answering(403, {"error": {"code": "note_forbidden", "message": "no"}})
    assert main(["attach", "NOTE-1", str(source)]) == 4


def test_attachments_lists_rows(capsys, answering) -> None:
    answering(200, [ROW])
    assert main(["attachments", "NOTE-1"]) == 0
    assert "plan.pdf" in capsys.readouterr().out


def test_attachment_get_writes_the_file(fake_api, tmp_path) -> None:
    target = tmp_path / "got.pdf"
    fake_api(lambda request: httpx.Response(200, content=b"%PDF-1.7"))
    assert main(["attachment-get", "NOTE-1", "7", "--out", str(target)]) == 0
    assert target.read_bytes() == b"%PDF-1.7"


def test_attachment_delete_has_no_prompt_and_reports_it(capsys, answering) -> None:
    seen = answering(204, {})
    assert main(["attachment-delete", "NOTE-1", "7"]) == 0
    assert seen[0].method == "DELETE"
    assert "7" in capsys.readouterr().out
