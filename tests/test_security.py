from __future__ import annotations

import logging

from nexora.logging_utils import JsonFormatter, RedactionFilter
from nexora.security import CredentialStore, mask_secret, redact_url_credentials


def test_redact_url_credentials():
    assert redact_url_credentials("http://alice:pw@1.1.1.1:8080") == "http://alice:***@1.1.1.1:8080"
    assert "pw" not in redact_url_credentials("socks5://bob:hunter2@h:1")


def test_redaction_filter_scrubs_message_and_args():
    f = RedactionFilter({"known-secret"})
    record = logging.LogRecord("t", logging.ERROR, __file__, 1,
                               "proxy http://u:p@h:1 and known-secret", None, None)
    f.filter(record)
    text = record.getMessage()
    assert "p@h:1" not in text and "known-secret" not in text


def test_json_formatter_is_one_line():
    formatter = JsonFormatter()
    record = logging.LogRecord("nexora.test", logging.INFO, __file__, 1, "hello", None, None)
    record.custom = "x"
    out = formatter.format(record)
    assert out.startswith("{") and out.endswith("}") and "\n" not in out
    assert '"custom": "x"' in out


def test_mask_secret():
    assert mask_secret("abcdef") == "a****f"
    assert mask_secret("") == ""
    assert mask_secret("ab") == "**"


def test_credential_store_roundtrip():
    store = CredentialStore()
    store.set_password("ref1", "secret")
    assert store.get_password("ref1") == "secret"
    store.delete_password("ref1")
    assert store.get_password("ref1") is None
    assert store.ref_for(("http", "h", 1, "u")) == "proxy:http://u@h:1"


def test_credential_store_without_keyring_is_memory_only(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "keyring":
            raise ImportError("no keyring")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    store = CredentialStore()
    assert store.persistent is False
    store.set_password("r", "p")
    assert store.get_password("r") == "p"
