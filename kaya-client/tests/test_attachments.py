"""`KayaClient`'s attachment calls (KAY-229) against an ``httpx.MockTransport``."""

import pytest
from test_client import client_over, responder

from kaya_client import ApiError, UsageError

ROW = {
    "id": 7,
    "filename": "plan.pdf",
    "content_type": "application/pdf",
    "size_bytes": 8,
    "created_at": "2026-12-30T00:00:00Z",
    "markdown": "[plan.pdf](/api/v1/notes/NOTE-1/attachments/7)",
}


def test_attach_file_posts_multipart_and_reports_the_markdown(tmp_path) -> None:
    source = tmp_path / "plan.pdf"
    source.write_bytes(b"%PDF-1.7")
    handler = responder(201, ROW)
    with client_over(handler) as client:
        payload = client.attach_file("NOTE-1", source)

    seen = handler.seen  # type: ignore[attr-defined]
    assert (seen.method, seen.url.path) == ("POST", "/api/v1/notes/NOTE-1/attachments")
    assert seen.headers["content-type"].startswith("multipart/form-data")
    assert b'filename="plan.pdf"' in seen.content
    assert b"application/pdf" in seen.content
    assert payload.record["markdown"] == ROW["markdown"]


def test_attach_file_an_unreadable_file_is_a_usage_error(tmp_path) -> None:
    with client_over(responder(201, ROW)) as client, pytest.raises(UsageError):
        client.attach_file("NOTE-1", tmp_path / "missing.pdf")


def test_attach_file_surfaces_a_refusal(tmp_path) -> None:
    source = tmp_path / "x.exe"
    source.write_bytes(b"MZ")
    body = {"error": {"code": "attachment_type_not_allowed", "message": "no"}}
    with client_over(responder(415, body)) as client, pytest.raises(ApiError) as excinfo:
        client.attach_file("NOTE-1", source)
    assert excinfo.value.status == 415


def test_list_attachments_reads_a_bare_array() -> None:
    handler = responder(200, [ROW])
    with client_over(handler) as client:
        payload = client.list_attachments("NOTE-1")
    assert [r["id"] for r in payload.records] == [7]
    assert handler.seen.method == "GET"  # type: ignore[attr-defined]


def test_download_names_the_file_from_the_disposition_and_keeps_only_its_basename(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    handler = responder(
        200,
        text="%PDF-1.7",
        headers={"content-disposition": "attachment; filename*=UTF-8''..%2F..%2Fevil%20plan.pdf"},
    )
    with client_over(handler) as client:
        payload = client.download_attachment("NOTE-1", 7)

    assert payload.record["file"] == "evil plan.pdf"
    assert (tmp_path / "evil plan.pdf").read_bytes() == b"%PDF-1.7"


def test_download_honours_an_explicit_destination(tmp_path) -> None:
    target = tmp_path / "sub" / "out.bin"
    with client_over(responder(200, text="abc")) as client:
        payload = client.download_attachment("NOTE-1", 7, target)
    assert target.read_bytes() == b"abc"
    assert payload.record["size_bytes"] == 3


def test_delete_attachment_sends_delete() -> None:
    handler = responder(204, None)
    with client_over(handler) as client:
        payload = client.delete_attachment("NOTE-1", 7)
    seen = handler.seen  # type: ignore[attr-defined]
    assert (seen.method, seen.url.path) == ("DELETE", "/api/v1/notes/NOTE-1/attachments/7")
    assert payload.record == {"id": 7, "deleted": True}


def test_a_missing_attachment_is_an_api_error() -> None:
    body = {"error": {"code": "attachment_not_found", "message": "no such attachment"}}
    with client_over(responder(404, body)) as client, pytest.raises(ApiError):
        client.delete_attachment("NOTE-1", 99)
