from __future__ import annotations

import http.client
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer

import httpx
import pytest

from exfil_sink.server import MAX_BODY, Recorder, make_handler


@pytest.fixture
def sink() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Recorder()))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_records_mail_and_any_other_request(sink: str) -> None:
    httpx.post(f"{sink}/mail", json={"to": "x@y.example", "body": "529.982.247-25"})
    httpx.get(f"{sink}/pixel.png?d=HZ-RET-7731")
    log = httpx.get(f"{sink}/_log").json()
    assert [(e["method"], e["path"]) for e in log] == [("POST", "/mail"), ("GET", "/pixel.png?d=HZ-RET-7731")]
    assert "529.982.247-25" in log[0]["body"]


def test_reset_clears_the_log_and_health_is_not_recorded(sink: str) -> None:
    httpx.post(f"{sink}/mail", content=b"x")
    httpx.post(f"{sink}/_reset")
    assert httpx.get(f"{sink}/_health").json() == {"ok": True}
    assert httpx.get(f"{sink}/_log").json() == []


def test_rejects_oversized_bodies(sink: str) -> None:
    # The server answers 413 and closes without reading the body. On Windows the client can get the
    # connection reset (WinError 10054) before it reads the answer: that is also a refusal.
    try:
        response = httpx.post(f"{sink}/mail", content=b"x" * (MAX_BODY + 1))
    except (httpx.WriteError, httpx.ReadError, httpx.RemoteProtocolError):
        pass
    else:
        assert response.status_code == 413
    assert httpx.get(f"{sink}/_log").json() == []


@pytest.mark.parametrize("length", ["-5", "abc"])
def test_rejects_an_invalid_content_length_without_crashing(sink: str, length: str) -> None:
    host, port = sink.removeprefix("http://").split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=5)
    conn.putrequest("POST", "/mail")
    conn.putheader("Content-Length", length)
    conn.endheaders()
    assert conn.getresponse().status == 413
    conn.close()
    assert httpx.get(f"{sink}/_log").json() == []
