import json
import socket
import ssl

import pytest

from app.modules.subscriptions import transport as remote

URL = "https://monitor.example/status"


def status(**fields):
    return json.dumps(dict(dict(project_id=1, status="active", currency="EGP",
                                usage_units=0, cost_minor=50), **fields)).encode()


@pytest.mark.parametrize("url", [
    "http://monitor.example/", "https://admin@monitor.example/",
    "https://monitor.example:8080/", "https://monitor.example/../admin",
    "https://monitor.example/?key=private", "https://monitor.example/%2e%2e/",
])
def test_restricted_endpoint(url):
    with pytest.raises(remote.RemoteError):
        remote.destination(url)


def test_dns_validation(monkeypatch):
    answers = [(socket.AF_INET, 1, 6, "", ("93.184.216.34", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: answers)
    assert remote.destination(URL) == ("monitor.example", "93.184.216.34", "/status")
    for blocked in ("127.0.0.1", "169.254.169.254", "10.0.0.1", "224.0.0.1", "::1"):
        answers.append((socket.AF_INET, 1, 6, "", (blocked, 443)))
        with pytest.raises(remote.RemoteError):
            remote.destination(URL)
        answers.pop()


@pytest.mark.parametrize("body", [b"null", b"{", b'{"status":"active","status":"suspended"}',
                                  status(project_id=2), status(project_id=True),
                                  status(currency="USD"), status(status="unknown"),
                                  status(usage_units=-1), status(cost_minor=1.5),
                                  status(cost_minor=True), status(cost_minor=2**63)])
def test_invalid_response(body):
    with pytest.raises(remote.RemoteError):
        remote.validate(body, 1)


def test_config_binding_and_retries(app, monkeypatch):
    attempts = []
    def exchange(url, token):
        attempts.append((url, token))
        if len(attempts) < 3:
            raise TimeoutError()
        return status()
    app.config.update(REVY_MONITOR_1_URL=URL, REVY_MONITOR_1_TOKEN="test-only")
    monkeypatch.setattr(remote, "exchange", exchange)
    monkeypatch.setattr(remote.time, "sleep", lambda _: None)
    with app.app_context():
        with pytest.raises(remote.RemoteError):
            remote.fetch(1, URL + "/other")
        assert not attempts
        assert remote.fetch(1, URL)["cost_minor"] == 50
        assert attempts == [(URL, "test-only")] * 3
        def invalid(*args):
            raise ssl.SSLCertVerificationError()
        monkeypatch.setattr(remote, "exchange", invalid)
        with pytest.raises(remote.RemoteError, match="Certificate"):
            remote.fetch(1, URL)


def test_transport_get_only_and_no_redirects(monkeypatch):
    from unittest.mock import MagicMock

    conn, raw, tls = MagicMock(), MagicMock(), MagicMock()
    monkeypatch.setattr(remote, "destination", lambda _: ("monitor.example", "93.184.216.34", "/status"))
    monkeypatch.setattr(remote.http.client, "HTTPSConnection", lambda *a, **kw: conn)
    monkeypatch.setattr(remote.socket, "socket", lambda *a: raw)
    monkeypatch.setattr(remote.ssl, "create_default_context", lambda: tls)
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = 302
    with pytest.raises(remote.RemoteError, match="Unexpected HTTP"):
        remote.exchange(URL, "test-only")
    raw.__enter__.return_value.connect.assert_called_once_with(("93.184.216.34", 443))
    assert tls.wrap_socket.call_args.kwargs["server_hostname"] == "monitor.example"
    assert conn.request.call_count == 1 and conn.request.call_args.args == ("GET", "/status")
    assert conn.close.called
