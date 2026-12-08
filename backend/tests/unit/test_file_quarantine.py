"""Security regressions for quarantine and trusted scanner processing."""
import hashlib
import uuid
from types import SimpleNamespace

import pytest

from app.integrations.malware_scanning import clamav, sanitizer
from app.integrations.storage.quarantine import LocalQuarantine, StorageUnavailable
from app.modules.catalogue.files import service


def test_storage_is_private_and_keys_cannot_escape(tmp_path):
    quarantine = LocalQuarantine(str(tmp_path))
    key = quarantine.create(b"%PDF-document")
    assert quarantine.read(key, 100) == b"%PDF-document"
    assert (tmp_path / key).stat().st_mode & 0o777 == 0o600
    with pytest.raises(StorageUnavailable):
        quarantine.read("../outside", 100)
    tmp_path.chmod(0o755)
    with pytest.raises(StorageUnavailable):
        LocalQuarantine(str(tmp_path))


@pytest.mark.parametrize("response,expected", [(b"stream: OK\0", "clean"), (b"stream: test FOUND\0", "infected")])
def test_clamav_stream_protocol(monkeypatch, response, expected):
    class FakeSocket:
        def __init__(self):
            self.sent = bytearray()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, value):
            pass

        def connect(self, path):
            assert path == "/scanner"

        def sendall(self, data):
            self.sent.extend(data)

        def recv(self, size):
            return response

    conn = FakeSocket()
    monkeypatch.setattr(clamav.socket, "socket", lambda *args: conn)
    assert clamav.scan(b"%PDF-test", "/scanner") == expected
    assert conn.sent.startswith(b"zINSTREAM\0")
    assert b"%PDF-test" in conn.sent
    assert conn.sent.endswith(b"\0\0\0\0")


def test_sanitizer_fails_closed_when_unconfigured():
    with pytest.raises(sanitizer.SanitizerUnavailable):
        sanitizer.sanitize(b"%PDF-test", "", 100)


def test_worker_never_marks_unscanned_file_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("PREPZENTRA_QUARANTINE_DIR", str(tmp_path))
    monkeypatch.delenv("PREPZENTRA_CLAMAV_SOCKET", raising=False)
    quarantine = LocalQuarantine(str(tmp_path))
    data = b"%PDF-test"
    entry = SimpleNamespace(
        id=uuid.uuid4(), product_id=uuid.uuid4(), scan_status="pending",
        object_key=quarantine.create(data), sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )
    results = []
    monkeypatch.setattr(service.catalogue, "get_file", lambda *args, **kwargs: entry)
    monkeypatch.setattr(service.catalogue, "require_item", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.catalogue, "set_file_scan_result", lambda *args, **kwargs: results.append((args, kwargs)))
    monkeypatch.setattr(service, "audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.repository, "commit", lambda db: None)
    assert service.process_quarantined_file(entry.id, object()) == "failed"
    assert results[0][0][2:4] == ("failed", False)
    assert results[0][1]["object_key"] is None


def test_worker_scans_both_original_and_sanitized_output(tmp_path, monkeypatch):
    monkeypatch.setenv("PREPZENTRA_QUARANTINE_DIR", str(tmp_path))
    quarantine = LocalQuarantine(str(tmp_path))
    data = b"%PDF-unsafe-original"
    sanitized = b"%PDF-sanitized"
    entry = SimpleNamespace(
        id=uuid.uuid4(), product_id=uuid.uuid4(), scan_status="pending",
        object_key=quarantine.create(data), sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )
    scans, results = [], []
    monkeypatch.setattr(service.catalogue, "get_file", lambda *args, **kwargs: entry)
    monkeypatch.setattr(service.catalogue, "require_item", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.catalogue, "set_file_scan_result", lambda *args, **kwargs: results.append((args, kwargs)))
    monkeypatch.setattr(service.clamav, "scan", lambda payload, path: scans.append(payload) or "clean")
    monkeypatch.setattr(service.sanitizer, "sanitize", lambda payload, executable, limit: sanitized)
    monkeypatch.setattr(service, "audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.repository, "commit", lambda db: None)
    assert service.process_quarantined_file(entry.id, object()) == "clean"
    assert scans == [data, sanitized]
    assert results[0][0][2:6] == ("clean", True, hashlib.sha256(sanitized).hexdigest(), len(sanitized))
    assert quarantine.read(results[0][1]["object_key"], 100) == sanitized


def test_worker_does_not_publish_when_sanitizer_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("PREPZENTRA_QUARANTINE_DIR", str(tmp_path))
    monkeypatch.delenv("PREPZENTRA_PDF_SANITIZER", raising=False)
    quarantine = LocalQuarantine(str(tmp_path))
    data = b"%PDF-test"
    entry = SimpleNamespace(
        id=uuid.uuid4(), product_id=uuid.uuid4(), scan_status="pending",
        object_key=quarantine.create(data), sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )
    results = []
    monkeypatch.setattr(service.catalogue, "get_file", lambda *args, **kwargs: entry)
    monkeypatch.setattr(service.catalogue, "require_item", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.catalogue, "set_file_scan_result", lambda *args, **kwargs: results.append((args, kwargs)))
    monkeypatch.setattr(service.clamav, "scan", lambda *args: "clean")
    monkeypatch.setattr(service, "audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.repository, "commit", lambda db: None)
    assert service.process_quarantined_file(entry.id, object()) == "failed"
    assert results[0][0][2:4] == ("failed", False)
