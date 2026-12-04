from __future__ import annotations

import pytest

from nexora.url_diagnostics import diagnose


@pytest.fixture
async def site():
    from aiohttp import web

    async def ok(request):
        return web.Response(text="<html><title>OK</title><body>hello</body></html>",
                            content_type="text/html")

    async def denied(request):
        return web.Response(status=403, text="forbidden")

    async def challenge(request):
        return web.Response(status=403, text="<html>Just a moment... _cf_chl_opt</html>",
                            headers={"cf-mitigated": "challenge", "server": "cloudflare"})

    async def server_error(request):
        return web.Response(status=500, text="boom")

    async def rate(request):
        return web.Response(status=429, text="slow down")

    async def to_localhost(request):
        raise web.HTTPFound(str(request.url.with_host("localhost").with_path("/ok")))

    async def loop(request):
        raise web.HTTPFound("/loop")

    async def slow(request):
        import asyncio

        await asyncio.sleep(2)
        return web.Response(text="late")

    app = web.Application()
    app.router.add_get("/ok", ok)
    app.router.add_get("/403", denied)
    app.router.add_get("/cf", challenge)
    app.router.add_get("/500", server_error)
    app.router.add_get("/429", rate)
    app.router.add_get("/away", to_localhost)
    app.router.add_get("/loop", loop)
    app.router.add_get("/slow", slow)
    runner = web.AppRunner(app)
    await runner.setup()
    site_obj = web.TCPSite(runner, "127.0.0.1", 0)
    await site_obj.start()
    port = site_obj._server.sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", ["127.0.0.1"]
    await runner.cleanup()


@pytest.mark.asyncio
async def test_ok(site):
    base, allowed = site
    result = await diagnose(base + "/ok", allowed, timeout=5)
    assert result.ok and result.category == "ok" and result.status == 200
    assert result.dns_ok


@pytest.mark.asyncio
async def test_invalid_url():
    result = await diagnose("not a url", ["x"], timeout=2)
    assert result.category == "invalid_url"


@pytest.mark.asyncio
async def test_unapproved_host():
    result = await diagnose("https://example.com", [], timeout=2)
    assert result.category == "unauthorized" and result.blocked


@pytest.mark.asyncio
async def test_403_is_security_block(site):
    base, allowed = site
    result = await diagnose(base + "/403", allowed, timeout=5)
    assert result.blocked and result.category == "security_block"
    assert "403" in result.message


@pytest.mark.asyncio
async def test_cloudflare_challenge_detected(site):
    base, allowed = site
    result = await diagnose(base + "/cf", allowed, timeout=5)
    assert result.blocked
    assert "challenge" in (result.message + result.detail).lower()


@pytest.mark.asyncio
async def test_server_error_is_application(site):
    base, allowed = site
    result = await diagnose(base + "/500", allowed, timeout=5)
    assert result.category == "application" and not result.blocked


@pytest.mark.asyncio
async def test_rate_limit(site):
    base, allowed = site
    result = await diagnose(base + "/429", allowed, timeout=5)
    assert result.category == "rate_limited" and result.blocked


@pytest.mark.asyncio
async def test_redirect_to_unapproved_host_is_stopped(site):
    base, allowed = site
    result = await diagnose(base + "/away", allowed, timeout=5)
    assert result.category == "unauthorized" and result.blocked
    assert result.redirects


@pytest.mark.asyncio
async def test_redirect_loop(site):
    base, allowed = site
    result = await diagnose(base + "/loop", allowed, timeout=5)
    assert result.category == "redirect"


@pytest.mark.asyncio
async def test_timeout(site):
    base, allowed = site
    result = await diagnose(base + "/slow", allowed, timeout=0.4)
    assert result.category == "timeout"
