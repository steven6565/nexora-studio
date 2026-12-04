# Nexora Studio

A desktop proxy-intelligence and website-QA workbench for Windows 10/11 x64.
Nexora Studio imports and diagnoses large proxy lists, measures real connection
quality, and runs Playwright browser checks against sites you explicitly approve
— all in a local-only PySide6 application.

> **Scope.** Nexora Studio is a diagnostics and regression-testing tool. It does
> not rotate proxies in the browser, simulate scrolling or clicks, interact with
> advertising, or generate impressions, views or any other engagement metric.
> The browser engine only loads allow-listed hosts and reports what it observed.

---

## Features

### Proxy manager
- HTTP, HTTPS, SOCKS4 and SOCKS5, including authenticated proxies
- NST Gateway URI format
- Per-line auto-detection, so one file can mix formats
- TXT and JSON import (strings, objects, or `{"proxies": [...]}`)
- Duplicate removal and a validation report for skipped lines
- Bulk diagnostics with configurable timeout and concurrency (1–200)
- Exit IP, country, city, ISP, latency and structured failure reasons
- Search and filter by status, host, source or country
- TXT/JSON export (passwords are never exported)

### Dashboard
- Imported / active / inactive / unchecked proxy counts
- Average latency from successful checks
- Passed and failed QA runs
- Live CPU, system memory and application memory
- Recent activity list
- Every value is measured from the local database or host — nothing is sampled
  or invented.

### Website QA
- Playwright Chromium, headless or visible
- Configurable viewport, page timeout, settle time and parallelism (1–4)
- HTTP status, page title, console errors, screenshot capture
- Optional selector assertion (element must exist)
- Explicit host allow-list: a URL is blocked until its host is approved
- Saved run history with screenshot access
- Session cleanup in `finally` blocks so browser processes do not leak

### Workflows & sessions
- Allow-listed workflow builder: open, wait, assert-selector, assert-text, screenshot, extract
- Start/pause/resume/stop/stop-all, concurrency cap, live preview, per-run progress

### Updates
- GitHub release check on startup, stable/pre-release channels, download progress
- SHA-256 integrity, optional Ed25519 signature, pre-update backup, install/restart (Windows)

### Health & diagnostics
- URL diagnostics (DNS/TLS/timeout/redirect/403/Cloudflare), approved-domain revalidation
- Run health check: CPU, RAM, network, browser, database, disk, uptime, tests, updates

### Application
- Dark and light themes, animated page transitions, custom vector logo
- SQLite (WAL) local storage, no account and no cloud service
- Settings persisted as JSON in the user profile
- Structured JSON-lines logs with rotation and credential redaction
- Crash handler plus `faulthandler` dump
- Background work on a private asyncio loop — the UI never blocks on network or
  browser operations

---

## Requirements

| Component | Version |
|---|---|
| Windows | 10 or 11, x64 |
| Python (source builds) | 3.12 |
| PySide6 | 6.6+ |
| Playwright | 1.40+ with Chromium |
| Inno Setup (installer) | 6.3+ |

---

## Quick start (Windows, from source)

```bat
git clone https://github.com/<your-account>/nexora-studio.git
cd nexora-studio
setup.bat
start.bat
```

`setup.bat` creates `.venv`, installs `requirements-dev.txt` and downloads
Chromium. `start.bat` prefers a built executable in `dist\` and falls back to
`python main.py`.

Manual equivalent:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
playwright install chromium
python main.py
```

---

## Building the Windows release

```bat
build.bat        :: installer + portable ZIP, Chromium downloaded by the installer
build.bat full   :: same, with Chromium bundled offline (large)
```

`build.bat` runs the test suite first and aborts on failure. Outputs:

```
dist\NexoraStudio\NexoraStudio.exe      portable application folder
dist\NexoraStudio-Portable.zip          zipped portable build
dist\NexoraStudio-Setup.exe             Inno Setup installer
```

The installer offers an optional post-install step to download Chromium for
users who did not receive the `full` build.

### Continuous integration

`.github/workflows/build-windows.yml` runs on every push to `main`, on `v*` tags
and manually. It installs dependencies, runs `pytest`, builds the executable
with Chromium bundled, creates the portable ZIP, compiles the installer, and
attaches all artifacts to a GitHub release when the ref is a version tag.

```bat
git tag v1.1.0
git push origin v1.1.0
```

Release artifacts: `NexoraStudio-Setup.exe`, `NexoraStudio-Portable.zip`,
`nexora-studio-source.zip`, and the raw `NexoraStudio.exe`.

---

## Proxy input formats

| Format | Example |
|---|---|
| Host and port | `203.0.113.10:8080` |
| Scheme | `socks5://203.0.113.10:1080` |
| Scheme + auth | `http://alice:s3cret@203.0.113.10:8080` |
| Userinfo first | `alice:s3cret@203.0.113.10:8080` |
| Host, then userinfo | `203.0.113.10:8080@alice:s3cret` |
| Four segments | `203.0.113.10:8080:alice:s3cret` |
| Whitespace | `203.0.113.10 8080 alice s3cret` |
| CSV | `203.0.113.10,8080,alice,s3cret` or `socks5,203.0.113.10,1080,alice,s3cret` |
| IPv6 | `socks5://[2001:db8::1]:1080` |
| NST Gateway | `nst://gateway.example:8443?auth=alice:s3cret&proto=socks5` |

JSON accepts an array of strings, an array of objects
(`host`/`ip`/`address`, `port`, `type`/`protocol`, `username`, `password`,
or a `proxy` string), or an object with a `proxies`/`data`/`items` array.

Comments starting with `#`, `;` or `//` and blank lines are ignored.

---

## QA workflow

1. Open **Settings → Approved sites** and add the hostname you own or are
   authorised to test (for example `staging.example.com`).
2. Open **QA Runs**, enter the full URL and optionally a CSS selector that must
   exist on the page.
3. Press **Run test**. Nexora opens one Chromium context, records HTTP status,
   title, console errors and a screenshot, then closes the context.
4. Double-click a history row to open its screenshot.

Everything is local. There is no proxy rotation, no element clicking, no random
scrolling and no traffic-generation loop in the QA engine, by design.

---

## Data locations

| Data | Path |
|---|---|
| Database | `%APPDATA%\NexoraStudio\nexora.db` |
| Settings | `%APPDATA%\NexoraStudio\settings.json` |
| Logs | `%APPDATA%\NexoraStudio\logs\nexora.log` |
| Crash dump | `%APPDATA%\NexoraStudio\logs\crash.log` |
| Screenshots | `%APPDATA%\NexoraStudio\screenshots\` |

Set `NEXORA_DATA_DIR` to relocate everything (useful for portable use).
Set `PLAYWRIGHT_BROWSERS_PATH` to a Chromium installation; the bundled build
sets it automatically.

---

## Security

- Proxy passwords go to the OS keyring (`keyring`), never to SQLite or JSON.
- Without a keyring backend, passwords stay in memory for the session only.
- Logs are filtered so `scheme://user:password@host` becomes
  `scheme://user:***@host`.
- Exports omit passwords.
- No API keys or GitHub tokens are stored in the repository or the binary.

---

## Repository layout

```
main.py                     launcher and small CLI (--version, --install-browser)
nexora/
  app.py                    QApplication bootstrap, crash handler
  config.py                 settings dataclass + JSON persistence
  context.py                shared services passed to pages
  geo.py                    ipwho.is lookup
  logging_utils.py          JSON-lines logging + redaction
  models.py                 ProxyEndpoint, results, protocols
  paths.py                  per-OS data and resource paths
  proxy_checker.py          concurrent diagnostics (aiohttp / aiohttp-socks)
  proxy_parser.py           format detection, import, export
  qa_engine.py              Playwright QA runner with allow-list
  security.py               keyring store + secret masking
  storage.py                SQLite schema and repositories
  system_stats.py           psutil / procfs sampling
  ui_*.py                   theme, widgets, pages, main window
  worker.py                 asyncio ↔ Qt thread bridge
packaging/                  PyInstaller spec, Inno Setup, icon generator
tests/                      75 pytest cases
```

---

## Testing

```bat
python -m pytest -q
```

Covered: proxy parsing across all supported formats and failure cases,
de-duplication, SQLite lifecycle and status aggregation, credential redaction
and keyring fallback, settings clamping, QA host authorisation, blocked-host
handling, and network failure/progress/stop paths of the checker.

Current status of this source snapshot: the 75 core tests were executed and pass
on Linux. The Qt interface and the Windows packaging path must be built and
smoke-tested on a Windows 10/11 machine; `build.bat` and the CI workflow both run
the suite before packaging and fail the build if anything regresses.

---

## Troubleshooting

**“Chromium could not start”** — run `python -m playwright install chromium`
(or reinstall with the browser task enabled). In the installed app the
`--install-browser` flag does the same thing.

**Proxy shows “Inactive” immediately** — the proxy is unreachable, requires
credentials, or the check endpoint is blocked. Hover the status for the exact
error. Increase the timeout under Settings for slow proxies.

**Geo fields are blank** — the free `ipwho.is` service was rate-limited or the
exit IP is private. Diagnostics still record latency and success.

**Passwords lost after restart** — the machine has no usable keyring backend;
re-import the list or install the Windows credential backend.

**Antivirus flags the unsigned EXE** — the build is not code-signed. Sign with
`signtool` in CI if you distribute publicly, or build from source.

---

## Publishing to GitHub

```bat
git init
git add .
git commit -m "Nexora Studio 1.1.0"
git branch -M main
git remote add origin https://github.com/<your-account>/nexora-studio.git
git push -u origin main
```

Create the empty public repository first (`gh repo create nexora-studio --public --source . --push`
works too). Authenticate with `gh auth login` or a credential helper — never
commit a token. Pushing a `v*` tag triggers the release workflow.

---

## License

MIT — see [LICENSE](LICENSE).
