"""IP geolocation lookup (ipwho.is, no API key required)."""

from __future__ import annotations

import asyncio
import ipaddress

import aiohttp

from .models import GeoInfo

ENDPOINT = "https://ipwho.is/{ip}"


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


async def lookup(ip: str, session: aiohttp.ClientSession, timeout: float = 6.0) -> GeoInfo | None:
    if not _is_ip(ip):
        return None
    try:
        async with session.get(ENDPOINT.format(ip=ip),
                               timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                return None
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("success", False):
        return None
    connection = data.get("connection") or {}
    return GeoInfo(
        ip=str(data.get("ip") or ip),
        country=str(data.get("country") or ""),
        city=str(data.get("city") or ""),
        isp=str(connection.get("isp") or connection.get("org") or ""),
    )
