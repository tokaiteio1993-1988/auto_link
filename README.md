# auto_link

**Fast, multi-threaded broken link auditor, reporter, and HTML cleaner for Python.**

`auto_link` scans individual HTML files or entire website directory trees, checks hyperlinks and media assets concurrently, exports audit reports in **JSON**, **CSV**, or **Markdown**, and cleans or repairs broken references safely without breaking file encoding.

---

## Quick Start

```bash
pip install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
auto_link ./website/ -r --check --only-broken
```

---

## Installation & Upgrading

Requires **Python 3.10+**.

### Install directly from GitHub (no `git` required)

```bash
pip install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

For an isolated global CLI installation (recommended on Debian/Ubuntu with PEP 668), use [pipx](https://pipx.pypa.io/):

```bash
pipx install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

### Install from a local clone

```bash
pip install .
```

For development and running tests:

```bash
pip install -e ".[dev]"
```

After installation, `auto_link` is available as a native command on **Windows, Linux, and macOS**. You can also invoke it via `python -m auto_link` or `python auto_link.py`.

### Language / Idioma (English & Español)

The first time you run `auto_link` in a terminal, it asks you to choose **English** or **Español** and remembers your choice. / La primera vez que ejecutas `auto_link` en una terminal te pide elegir **English** o **Español** y recuerda tu elección.

```bash
auto_link --set-lang          # choose again / volver a elegir
auto_link --set-lang es       # save Spanish / guardar español
auto_link index.html --lang en   # one run only / solo esta ejecución
```

Priority: `--lang` > `AUTO_LINK_LANG` environment variable > saved choice > system language. In non-interactive runs (CI, pipes) it never prompts and falls back to the system language. The choice is stored in `%APPDATA%\auto_link\config.json` on Windows and `~/.config/auto_link/config.json` on Linux/macOS.

### Upgrading from v1.x

If you have a legacy v1.x single-file installation, run:

```bash
auto_link --update
```

Your local script will be updated to the lightweight v2 migration launcher (`auto_link.py`), which automatically installs the full modular v2.x package via `pip` on the next run.

---

## Usage Examples

### 1. Interactive check on a single file
```bash
auto_link index.html
```

### 2. Scan a website recursively (show only problems)
```bash
auto_link ./my_website/ -r --only-broken
```

### 3. CI/CD audit gate with report export
Runs non-interactively without editing any files and exits with code `1` if broken links are found:
```bash
auto_link ./my_website/ -r --check --report audit.md
auto_link ./my_website/ -r --dry-run --report audit.json
auto_link ./my_website/ -r --check --report audit.csv -q
```

### 4. Audit all HTML assets and local relative files
Checks `<a>`, `<img>`, `<link>`, `<script>`, `<iframe>`, `<source>`, `<audio>`, and `<video>` tags, resolving `<base href>`, root-relative paths, and URL-encoded filenames:
```bash
auto_link ./my_website/ -r --all-tags --check-local --check
```

### 5. Skip bot-blocking domains and URL patterns
```bash
auto_link ./my_website/ -r \
  --exclude-domain linkedin.com \
  --exclude-domain x.com \
  --ignore "localhost|127\.0\.0\.1|/drafts/" \
  --check
```

### 6. Automatically clean broken links in place (with `.bak` backup)
```bash
auto_link index.html --in-place --unwrap
```

### 7. Export a complete cleaned copy to another folder
Preserves the full subdirectory tree. Files with broken links are cleaned; untouched files (or files skipped during cleaning) are copied byte-for-byte so the output directory always mirrors the scanned HTML files:
```bash
auto_link ./my_website/ -r --unwrap -o ./cleaned_website/
```

### 8. Check for updates and upgrade
```bash
auto_link --update
```

---

## Cleaning Modes

| Mode | Flag | Behavior | Example (`<a href="404">Read more</a>`) |
|---|---|---|---|
| **Unwrap** | `--unwrap` | Removes broken `<a>` tags while keeping their text; removes broken void/asset tags (`<img>`, `<script>`, etc.) | `Read more` |
| **Decompose** | `--decompose` | Deletes the entire broken tag and all of its inner content | *(removed)* |
| **Replace** | Interactive option `3` | Prompts once per unique broken URL to replace all occurrences, unwrap, or skip | `<a href="new-url">Read more</a>` |
| **Check / Dry Run** | `--check` / `--dry-run` | Read-only audit; modifies no files and exits `1` if broken links exist | *(unchanged)* |

---

## CLI Reference

| Flag | Default | Description |
|---|---|---|
| `target` | *(required)* | Path to an HTML file or a directory containing HTML files |
| `-r, --recursive` | `false` | Recursively scan subdirectories for `.html`/`.htm` files (skips `cleaned_*.html`) |
| `-w, --workers <N>` | `10` | Number of concurrent worker threads |
| `-t, --timeout <S>` | `8` | HTTP request timeout in seconds |
| `--retries <N>` | `2` | Retries with exponential backoff for transient errors and HTTP `429` |
| `-o, --output <PATH>` | *(none)* | Output file or directory path (preserves subdirs; mutually exclusive with `-i`) |
| `-i, --in-place` | `false` | Overwrite original files in place after writing a byte-exact `.bak` backup |
| `--check-local` | `false` | Verify local and relative file paths on disk |
| `--all-tags` | `false` | Also check `<img>`, `<link>`, `<script>`, `<iframe>`, `<source>`, `<audio>`, and `<video>` |
| `--ignore <REGEX>` | *(none)* | Skip URLs matching a regular expression (repeatable) |
| `--exclude-domain <DOMAIN>` | *(none)* | Skip a domain and all of its subdomains (repeatable) |
| `--unwrap` | *(none)* | Non-interactive: unwrap broken `<a>` links and remove broken asset tags |
| `--decompose` | *(none)* | Non-interactive: delete broken tags and their contents |
| `--check`, `--dry-run` | *(none)* | Non-interactive read-only audit mode |
| `--report <PATH>` | *(none)* | Export audit report (format inferred from `.json`, `.csv`, `.md`) |
| `--report-format <FMT>` | *(inferred)* | Explicit report format (`json`, `csv`, `md`) |
| `--only-broken` | `false` | Hide working links in console output |
| `-q, --quiet` | `false` | Minimal output (only errors and summaries for files with broken links) |
| `--no-survey` | `false` | Disable the interactive feedback prompt at the end of a run |
| `--lang <en\|es>` | *(saved choice)* | Interface language for this run only |
| `--set-lang [en\|es]` | N/A | Save the default interface language (asks interactively if no value) and exit |
| `--update` | `false` | Check GitHub for a newer release and upgrade via `pip` |
| `-v, --version` | N/A | Show the installed version and exit |

---

## Exit Codes

| Code | Meaning |
|---|---|
| `0` | Completed successfully with no I/O errors (and no broken links in `--check` mode) |
| `1` | Broken links found in `--check`/`--dry-run` mode, file read/write error, or failed update |
| `2` | Invalid CLI arguments (for example, mutually exclusive flags or invalid regex) |

---

## Architecture & Safety Guarantees

* **Bounded Concurrency & Session Pooling:** Uses a single shared `ThreadPoolExecutor` across all scanned files and a bounded `LifoQueue` pool of `requests.Session` objects with properly sized `HTTPAdapter` pools. Duplicate URLs within a document are deduplicated before dispatching requests, and per-host semaphores limit concurrent hits to the same server.
* **Smart Detection & Rate-Limit Safety:** Sends lightweight `HEAD` requests first and falls back automatically to streamed `GET` when servers reject `HEAD`. Transient `502`/`503`/`504`, timeouts, and `429` responses are retried with bounded backoff. Persistent `429` responses are logged as **warnings** and are never modified or deleted.
* **Encoding & Backup Integrity:** Preserves original file encodings (`UTF-8`, `UTF-8 BOM`, `<meta charset>`, `Windows-1252`, `Latin-1`). Because edited documents are serialized by BeautifulSoup (`html.parser`), minor whitespace or HTML entity normalization may occur; `--in-place` always creates a byte-exact `.bak` backup first and aborts if the backup fails.
* **CI/CD & Cross-Platform Ready:** Automatically disables ANSI colors when stdout is not a TTY or when `NO_COLOR` is set, configures UTF-8 console output on Windows, and skips interactive prompts on non-TTY terminals or automated runs.

---

## Development & Testing

Install development dependencies and run the offline test suite (uses a local in-memory HTTP server, so no internet access is required):

```bash
pip install -e ".[dev]"
pytest
```

Automated CI runs the full test suite on GitHub Actions across **Ubuntu** and **Windows** for **Python 3.10, 3.11, 3.12, and 3.13**.

---

## Repository Structure

```text
auto_link/
├── pyproject.toml           # Package metadata, dependencies, CLI entrypoint
├── auto_link.py             # Legacy v1.x --update migration shim and direct runner
├── LICENSE                  # MIT License
├── README.md                # Project documentation
├── .github/workflows/ci.yml # Multi-OS pytest GitHub Actions workflow
├── src/auto_link/
│   ├── __init__.py          # Single-source package version and public API
│   ├── __main__.py          # `python -m auto_link` entrypoint
│   ├── checker.py           # Pooled HTTP checker, retries, exclusions, caching
│   ├── processor.py         # HTML parsing, <base href>, tag extraction, cleaning
│   ├── reporters.py         # JSON, CSV, and Markdown report exporters
│   ├── updater.py           # PEP 440 version checker and pip self-updater
│   ├── console.py           # Terminal ANSI and Windows UTF-8 setup
│   ├── i18n.py              # English/Spanish messages and saved language preference
│   └── cli.py               # CLI argument parser and execution entrypoint
└── tests/
    ├── conftest.py          # Local HTTP test server fixture
    ├── test_checker.py      # Checker, retries, caching, and exclusions tests
    ├── test_processor.py    # HTML parsing, encoding, BOM, and output tests
    ├── test_reporters.py    # JSON, CSV, and Markdown export tests
    ├── test_updater.py      # SemVer/PEP 440 updater and migration shim tests
    ├── test_i18n.py         # Language selection, persistence, and translation tests
    └── test_cli.py          # End-to-end CLI and exit-code tests
```

---

## License & Feedback

Released under the [MIT License](LICENSE).

| **Found auto_link useful?** | **Report an issue or suggest an improvement** |
|:---:|:---:|
| Support the project by giving it a star on GitHub:<br><br>[Star repository on GitHub](https://github.com/tokaiteio1993-1988/auto_link) | Browse existing discussions or open a new report:<br><br>[View Issues](https://github.com/tokaiteio1993-1988/auto_link/issues) \| [Open New Issue](https://github.com/tokaiteio1993-1988/auto_link/issues/new) |
