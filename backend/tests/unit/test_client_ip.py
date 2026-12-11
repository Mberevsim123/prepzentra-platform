from types import SimpleNamespace

from app.core import rate_limit


class _Headers(dict):
    def get(self, key, default=None):  # case-insensitive like Starlette's Headers
        return super().get(key.lower(), default)


def _req(headers, peer="10.0.0.7"):
    return SimpleNamespace(headers=_Headers({k.lower(): v for k, v in headers.items()}), client=SimpleNamespace(host=peer))


def test_uses_socket_peer_by_default(monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "CLIENT_IP_HEADER", "")
    assert rate_limit.client_ip(_req({"X-Real-IP": "1.2.3.4"})) == "10.0.0.7"


def test_uses_configured_edge_header(monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "CLIENT_IP_HEADER", "X-Real-IP")
    assert rate_limit.client_ip(_req({"X-Real-IP": "102.89.1.5"})) == "102.89.1.5"
    # Missing header falls back to the peer rather than failing open to a shared "unknown" bucket.
    assert rate_limit.client_ip(_req({})) == "10.0.0.7"
