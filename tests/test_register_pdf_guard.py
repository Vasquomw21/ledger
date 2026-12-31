"""A PDF the register cannot read is noted and does not stop the run."""
import zlib

import pytest

import build_register as br


@pytest.fixture(autouse=True)
def _no_size_floor(monkeypatch):
    monkeypatch.setattr(br, "PDF_SIZE_FLOOR_BYTES", 0)


def _pdf(text: str, pages: str = "/Kids [3 0 R] /Count 1", info: str = "") -> bytes:
    stream = zlib.compress(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode())
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages {pages} >>".encode(),
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" /Filter /FlateDecode >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R {info} >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return out


def _registered(tmp_path, data: bytes) -> dict:
    path = tmp_path / "smith_2020.pdf"
    path.write_bytes(data)
    rec = br.new_record(path)
    br.parse_filename(rec)
    br.parse_pdf(rec)
    return rec


def test_a_sound_pdf_reads_as_before(tmp_path):
    rec = _registered(tmp_path, _pdf("Published 2020"))
    assert rec["meta_year"] == "2020"
    assert rec["parse_failed"] is False
    assert rec["notes"] == []


def test_a_pdf_with_no_page_tree_is_noted_and_does_not_raise(tmp_path):
    rec = _registered(tmp_path, _pdf("Published 2020", pages="/Kids 9 0 R /Count 1"))
    assert rec["parse_failed"] is True
    assert any(note.startswith("pdf_page_read_error") for note in rec["notes"])


def test_unreadable_metadata_does_not_hide_readable_pages(tmp_path, monkeypatch):
    def broken(self):
        raise ValueError("damaged info dictionary")
    monkeypatch.setattr(br.PdfReader, "metadata", property(broken))
    rec = _registered(tmp_path, _pdf("Published 2020"))
    assert rec["meta_year"] == "2020"
    assert rec["parse_failed"] is False
    assert any(note.startswith("pdf_metadata_read_error") for note in rec["notes"])
