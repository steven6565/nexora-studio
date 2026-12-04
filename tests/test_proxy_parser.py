from __future__ import annotations

import json

import pytest

from nexora.models import ProxyProtocol
from nexora.proxy_parser import (
    dedupe, export_lines, parse_any, parse_json, parse_line, parse_text,
)


def test_simple_host_port():
    ep = parse_line("1.2.3.4:8080")
    assert (ep.host, ep.port, ep.protocol) == ("1.2.3.4", 8080, ProxyProtocol.HTTP)
    assert ep.username is None


def test_scheme_and_auth():
    ep = parse_line("socks5://alice:s3cret@proxy.example.com:1080")
    assert ep.protocol is ProxyProtocol.SOCKS5
    assert ep.username == "alice"
    assert ep.password == "s3cret"
    assert ep.host == "proxy.example.com"


def test_userinfo_before_host():
    ep = parse_line("bob:pw@10.0.0.1:3128")
    assert (ep.host, ep.port, ep.username, ep.password) == ("10.0.0.1", 3128, "bob", "pw")


def test_host_port_then_userinfo():
    ep = parse_line("10.0.0.1:3128@bob:pw")
    assert (ep.host, ep.port, ep.username, ep.password) == ("10.0.0.1", 3128, "bob", "pw")


def test_four_part_colon_format():
    ep = parse_line("10.0.0.1:3128:bob:pw")
    assert (ep.host, ep.port, ep.username, ep.password) == ("10.0.0.1", 3128, "bob", "pw")


def test_nst_gateway():
    ep = parse_line("nst://gateway.nexora.io:8443?auth=alice:pw&proto=socks5")
    assert ep.protocol is ProxyProtocol.SOCKS5
    assert ep.username == "alice" and ep.password == "pw"
    assert ep.port == 8443


def test_nst_plain():
    ep = parse_line("nst://gateway.nexora.io:8443")
    assert ep.protocol is ProxyProtocol.HTTP


def test_ipv6():
    ep = parse_line("socks5://[2001:db8::1]:9050")
    assert ep.host == "2001:db8::1"
    assert ep.port == 9050


def test_https_scheme():
    assert parse_line("https://h.example:443").protocol is ProxyProtocol.HTTPS


def test_comments_and_blanks_skipped():
    report = parse_text("# comment\n\n; another\n   \n1.1.1.1:80\n")
    assert len(report.proxies) == 1
    assert report.errors == []


def test_invalid_lines_reported_not_raised():
    report = parse_text("1.1.1.1:99999\nnot a proxy\n1.1.1.1:abc\n")
    assert len(report.proxies) == 0
    assert len(report.errors) == 3


def test_dedupe_within_import():
    report = parse_text("1.1.1.1:80\nhttp://1.1.1.1:80\n1.1.1.1:80\n")
    assert len(report.proxies) == 1
    assert report.duplicates == 2


def test_credentials_distinguish_entries():
    report = parse_text("1.1.1.1:80\na:p@1.1.1.1:80\nb:p@1.1.1.1:80")
    assert len(report.proxies) == 3


def test_json_string_list():
    report = parse_json(json.dumps(["1.1.1.1:1", "socks4://2.2.2.2:2"]))
    assert [p.protocol for p in report.proxies] == [ProxyProtocol.HTTP, ProxyProtocol.SOCKS4]


def test_json_object_list():
    payload = json.dumps([
        {"host": "1.1.1.1", "port": 8080, "type": "socks5", "username": "u", "password": "p"},
        {"proxy": "2.2.2.2:9090"},
        {"ip": "3.3.3.3", "port": "3128"},
    ])
    report = parse_json(payload)
    assert len(report.proxies) == 3
    assert report.proxies[0].protocol is ProxyProtocol.SOCKS5
    assert report.proxies[0].password == "p"


def test_json_wrapped_object():
    report = parse_json(json.dumps({"proxies": ["1.1.1.1:1"]}))
    assert len(report.proxies) == 1


def test_json_bad_items_collected():
    report = parse_json(json.dumps([{"nope": 1}, "1.1.1.1:2"]))
    assert len(report.proxies) == 1
    assert len(report.errors) == 1


def test_parse_any_detects_json():
    assert len(parse_any('["1.1.1.1:1"]').proxies) == 1
    assert len(parse_any("1.1.1.1:1").proxies) == 1


def test_dedupe_across_lists():
    a = parse_text("1.1.1.1:1\n2.2.2.2:2").proxies
    b = parse_text("2.2.2.2:2\n3.3.3.3:3").proxies
    unique, removed = dedupe(a + b)
    assert len(unique) == 3 and removed == 1


def test_export_never_contains_password():
    ep = parse_line("http://alice:topsecret@1.1.1.1:8080")
    text = export_lines([ep])
    as_json = export_lines([ep], fmt="json")
    assert "topsecret" not in text and "topsecret" not in as_json
    assert "alice" in text
    assert "topsecret" not in ep.safe_label()
    assert "topsecret" not in repr(ep)


def test_whitespace_format():
    ep = parse_line("1.1.1.1 8080 bob pw")
    assert ep.username == "bob" and ep.password == "pw"


def test_csv_rows():
    ep = parse_line("1.1.1.1,8080")
    assert (ep.host, ep.port) == ("1.1.1.1", 8080)
    ep = parse_line("1.1.1.1,8080,bob,pw")
    assert (ep.username, ep.password) == ("bob", "pw")
    ep = parse_line("socks5,1.1.1.1,1080,bob,pw")
    assert ep.protocol is ProxyProtocol.SOCKS5 and ep.port == 1080
    ep = parse_line("1.1.1.1,1080,socks4,bob,pw")
    assert ep.protocol is ProxyProtocol.SOCKS4 and ep.password == "pw"


def test_port_out_of_range():
    with pytest.raises(ValueError):
        parse_line("1.1.1.1:0")
    with pytest.raises(ValueError):
        parse_line("1.1.1.1:70000")


def test_unsupported_scheme():
    with pytest.raises(ValueError):
        parse_line("ftp://1.1.1.1:21")
