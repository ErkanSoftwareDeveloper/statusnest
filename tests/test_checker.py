import socket

import httpx
import pytest

from app.services import checker


def fake_dns(monkeypatch, *answers):
    """Return the next answer on every lookup, like a rebinding DNS server."""
    remaining = list(answers)

    def getaddrinfo(host, port, *args, **kwargs):
        addresses = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


class Body(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b"ok"


def capture_requests(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def client(**kwargs):
        return real_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(checker.httpx, "AsyncClient", client)


@pytest.mark.asyncio
async def test_connects_to_the_validated_address(monkeypatch):
    fake_dns(monkeypatch, ["93.184.216.34"], ["127.0.0.1"])
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, stream=Body())

    capture_requests(monkeypatch, handler)
    result = await checker.check_url("https://example.com:8443/health?full=1")

    assert result["is_up"]
    [request] = seen
    assert request.url.host == "93.184.216.34"
    assert request.url.raw_path == b"/health?full=1"
    assert request.headers["host"] == "example.com:8443"
    assert request.extensions["sni_hostname"] == "example.com"


@pytest.mark.asyncio
async def test_tries_the_next_address_after_a_connection_error(monkeypatch):
    fake_dns(monkeypatch, ["93.184.216.34", "93.184.216.35"])

    def handler(request):
        if request.url.host == "93.184.216.34":
            raise httpx.ConnectError("unreachable", request=request)
        return httpx.Response(204, stream=Body())

    capture_requests(monkeypatch, handler)
    assert (await checker.check_url("http://example.com/"))["status_code"] == 204


@pytest.mark.asyncio
async def test_stops_reading_a_large_response(monkeypatch):
    fake_dns(monkeypatch, ["93.184.216.34"])
    sent = []

    class Endless(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(1000):
                sent.append(1)
                yield b"x" * 65536

    capture_requests(monkeypatch, lambda request: httpx.Response(200, stream=Endless()))

    assert (await checker.check_url("http://example.com/"))["is_up"]
    assert len(sent) < 40
