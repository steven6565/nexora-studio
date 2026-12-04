from __future__ import annotations

import pytest

from nexora.qa_engine import NotAuthorized, assert_authorized, host_of, normalize_url


def test_host_of():
    assert host_of("https://Example.com/path?q=1") == "example.com"
    assert host_of("http://127.0.0.1:8000") == "127.0.0.1"
    assert host_of("ftp://example.com") is None
    assert host_of("not a url") is None
    assert host_of("") is None


def test_normalize_url():
    assert normalize_url("example.com") == "https://example.com"
    assert normalize_url("  https://a.b/c  ") == "https://a.b/c"
    with pytest.raises(ValueError):
        normalize_url("")
    with pytest.raises(ValueError):
        normalize_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        normalize_url("ftp://example.com")


def test_assert_authorized_requires_exact_host():
    assert assert_authorized("https://example.com/x", ["example.com"]) == "example.com"
    with pytest.raises(NotAuthorized):
        assert_authorized("https://sub.example.com", ["example.com"])
    with pytest.raises(NotAuthorized):
        assert_authorized("https://evil.com", ["example.com"])
    with pytest.raises(NotAuthorized):
        assert_authorized("https://example.com", [])
    # a lookalike suffix must not pass
    with pytest.raises(NotAuthorized):
        assert_authorized("https://example.com.evil.io", ["example.com"])


def test_authorization_error_is_actionable():
    with pytest.raises(NotAuthorized) as info:
        assert_authorized("https://evil.com", [])
    assert "Approved sites" in str(info.value)


@pytest.mark.asyncio
async def test_run_check_blocks_unapproved_without_playwright():
    from nexora.qa_engine import QaRunner

    runner = QaRunner(headless=True)
    # Browser never started; authorization must fail first, not raise QaUnavailable.
    result = await runner.run_check("https://unapproved.example", allowed_hosts=[])
    assert result.status == "blocked"
    assert not result.ok
