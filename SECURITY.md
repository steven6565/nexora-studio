# Security policy

## Reporting

Open a private security advisory on the repository, or contact the maintainer
directly. Please do not file public issues for credential leaks.

## Design notes

- Proxy passwords are stored in the operating-system keyring, not in SQLite and
  not in `settings.json`.
- If no keyring backend is available, passwords are kept in memory for the
  current session and disappear on exit.
- All log lines pass through a redaction filter that masks `scheme://user:pw@`.
- The QA engine refuses to load hosts that are not explicitly approved in the
  local allow-list.
- No tokens, credentials or API keys are compiled into the application.
