"""Asynchronous HTTP entry point with connection pooling for platform requests."""
import httpx

_CLIENTS: dict[str | None, httpx.AsyncClient] = {}


def get_client(*, proxy: str | None = None) -> httpx.AsyncClient:
    client = _CLIENTS.get(proxy)
    if client is None or client.is_closed:
        limits = httpx.Limits(max_connections=40, max_keepalive_connections=16)
        client = httpx.AsyncClient(proxy=proxy, limits=limits, timeout=20)
        _CLIENTS[proxy] = client
    return client


async def close_clients() -> None:
    clients = list(_CLIENTS.values())
    _CLIENTS.clear()
    for client in clients:
        if not client.is_closed:
            await client.aclose()


async def request(method, url, *, proxy=None, **kwargs):
    kwargs.setdefault('timeout', 20)
    client = get_client(proxy=proxy)
    response = await client.request(method, url, **kwargs)
    response.raise_for_status()
    return response
