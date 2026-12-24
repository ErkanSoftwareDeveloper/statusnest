import asyncio
import time

import httpx

from app.services.url_security import UnsafeURL, validate_public_url

TIMEOUT_SECONDS = 10.0
MAX_BODY_BYTES = 1024 * 1024


async def _request_status(url: str) -> int:
    addresses = await validate_public_url(url)
    target = httpx.URL(url)
    hostname = target.raw_host.decode("ascii")

    async with httpx.AsyncClient(
        timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False
    ) as client:
        for position, address in enumerate(addresses, start=1):
            try:
                # Connect to the address that passed validation. Resolving the
                # name again would let a DNS answer change in between.
                async with client.stream(
                    "GET",
                    target.copy_with(host=address),
                    headers={"Host": target.netloc.decode("ascii")},
                    extensions={"sni_hostname": hostname},
                ) as response:
                    received = 0
                    async for chunk in response.aiter_raw():
                        received += len(chunk)
                        if received >= MAX_BODY_BYTES:
                            break
                    return response.status_code
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if position == len(addresses):
                    raise

    raise UnsafeURL("Hostname resolved to no addresses")


async def check_url(url: str) -> dict:
    start_time = time.perf_counter()

    try:
        async with asyncio.timeout(TIMEOUT_SECONDS * 3):
            status_code = await _request_status(url)
        is_up = 200 <= status_code < 400
    except (UnsafeURL, httpx.RequestError, TimeoutError):
        status_code = None
        is_up = False

    return {
        "status_code": status_code,
        "response_time_ms": int((time.perf_counter() - start_time) * 1000),
        "is_up": is_up,
    }
