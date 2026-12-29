# auto_link

**English** | [Español](README.es.md)

**Fast, multi-threaded broken link auditor, reporter, and HTML cleaner for Python.**

`auto_link` scans single HTML files or whole website folders, checks links and media assets concurrently, exports audit reports in **JSON**, **CSV**, or **Markdown**, and cleans or repairs broken references safely without breaking the file encoding.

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

For development and running tests (editable install, so the installed command always matches your working copy):

```bash
pip install -e ".[dev]"
```

After installation, `auto_link` is available as a command on **Windows, Linux, and macOS**. You can also run it with `python -m auto_link` or `python auto_link.py`.

### Language (English & Spanish)

The first time you run `auto_link` in a terminal, it asks you to choose **English** or **Español** and remembers your choice.

```bash
auto_link --set-lang          # choose again
auto_link --set-lang es       # save Spanish
auto_link index.html --lang en   # this run only
```

Priority: `--lang` > `AUTO_LINK_LANG` environment variable > saved choice > system language. Non-interactive runs (scripts, pipes) never prompt and fall back to the system language. The choice is stored in `%APPDATA%\auto_link\config.json` on Windows and `~/.config/auto_link/config.json` on Linux/macOS.

### Upgrading from v1.x

If you have a legacy v1.x single-file installation, run:

```bash
auto_link --update
```

Your local script is replaced by the lightweight v2 migration launcher (`auto_link.py`), which installs the full modular v2.x package on the next run.

### `error: externally-managed-environment` (Kali, Debian, Ubuntu)

These systems protect their Python (PEP 668), so `pip` cannot install into it. Since v2.2.0, `auto_link --update` detects this and installs with **pipx** automatically. If pipx is missing, or you are on an older version whose update fails with this error, run once:

```bash
sudo apt install pipx
pipx ensurepath
which -a auto_link              # shows any old auto_link launcher
sudo rm /path/to/old/auto_link  # remove the old launcher it printed (not ~/.local/bin/auto_link)
pipx install --force https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

Open a new terminal afterwards. Future `auto_link --update` runs keep working, because pipx's own environment accepts `pip`.

---

## Usage Examples

### 1. Interactive check of a single file
```bash
auto_link index.html
```

### 2. Scan a website recursively (show only problems)
```bash
auto_link ./my_website/ -r --only-broken
```

### 3. Read-only audit with report export
Runs non-interactively without editing any files and exits with code `1` if broken links are found:
```bash
auto_link ./my_website/ -r --check --report audit.md
auto_link ./my_website/ -r --dry-run --report audit.json
auto_link ./my_website/ -r --check --report audit.csv -q
```

### 4. Audit all assets and local files
Checks `<a>`, `<img>` (`src` and every `srcset` candidate), `<link>`, `<script>`, `<iframe>`, `<source>` (`src`/`srcset`), `<audio>`, `<video>` (`src`/`poster`), `<track>`, `<embed>`, and `<object data>`, resolving `<base href>`, root-relative paths, and URL-encoded file names:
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

### 6. Clean broken links in place (with backup)
```bash
auto_link index.html --in-place --unwrap
```
Each run saves a new backup first (`index.html.bak`, then `index.html.bak.1`, `index.html.bak.2`…), so the first `.bak` always holds the original file.

### 7. Export a complete cleaned copy to another folder
Keeps the full subfolder tree. Files with broken links are cleaned; untouched files (or files skipped during cleaning) are copied byte for byte, so the output folder always mirrors the scanned HTML files:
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
| **Unwrap** | `--unwrap` | Removes broken `<a>`/`<object>` tags but keeps their content; removes broken asset tags (`<img>`, `<script>`, etc.) | `Read more` |
| **Decompose** | `--decompose` | Deletes the whole broken tag and everything inside it | *(removed)* |
| **Replace** | Interactive option `3` | Asks once per unique broken URL to replace all its occurrences, unwrap, or skip | `<a href="new-url">Read more</a>` |
| **Check / Dry Run** | `--check` / `--dry-run` | Read-only audit; modifies no files and exits `1` if broken links exist | *(unchanged)* |

Optional attributes are handled gently in every mode: a broken `srcset` candidate is removed from the list (the image keeps its other candidates), and a broken `poster` is removed without deleting the `<video>`. A `<picture><source>` left with no candidates is removed.

---

## CLI Reference

| Flag | Default | Description |
|---|---|---|
| `target` | *(required)* | Path to an HTML file or a folder containing HTML files |
| `-r, --recursive` | `false` | Also scan subfolders for `.html`/`.htm` files (skips `cleaned_*.html`) |
| `-w, --workers <N>` | `10` | Number of concurrent worker threads |
| `-t, --timeout <S>` | `8` | HTTP request timeout in seconds |
| `--retries <N>` | `2` | Retries with exponential backoff for transient errors and HTTP `429` |
| `-o, --output <PATH>` | *(none)* | Output file or folder (keeps subfolders; cannot be combined with `-i`) |
| `-i, --in-place` | `false` | Overwrite the original files after saving a byte-exact backup (`.bak`, `.bak.1`, … never overwritten) |
| `--check-local` | `false` | Verify that local and relative file paths exist on disk |
| `--all-tags` | `false` | Also check images and assets: `<img>` `src`/`srcset`, `<link>`, `<script>`, `<iframe>`, `<source>` `src`/`srcset`, `<audio>`, `<video>` `src`/`poster`, `<track>`, `<embed>`, `<object data>` |
| `--ignore <REGEX>` | *(none)* | Skip URLs matching a regular expression (repeatable) |
| `--exclude-domain <DOMAIN>` | *(none)* | Skip a domain and all its subdomains (repeatable) |
| `--unwrap` | *(none)* | Non-interactive: unwrap broken `<a>` links and remove broken asset tags |
| `--decompose` | *(none)* | Non-interactive: delete broken tags and their contents |
| `--check`, `--dry-run` | *(none)* | Non-interactive read-only audit |
| `--report <PATH>` | *(none)* | Export an audit report (format inferred from `.json`, `.csv`, `.md`) |
| `--report-format <FMT>` | *(inferred)* | Explicit report format (`json`, `csv`, `md`) |
| `--only-broken` | `false` | Hide working links in the console output |
| `-q, --quiet` | `false` | Minimal output (only errors and summaries of files with broken links) |
| `--no-survey` | `false` | Disable the feedback prompt at the end of a run |
| `--lang <en\|es>` | *(saved choice)* | Interface language for this run only |
| `--set-lang [en\|es]` | N/A | Save the default interface language (asks if no value is given) and exit |
| `--update` | `false` | Check GitHub for a newer release and upgrade via `pip` |
| `-v, --version` | N/A | Show the installed version and exit |

---

## Exit Codes

Each kind of failure has its own code (also available in Python as `auto_link.ExitCode`). If several problems happen in one run, the **highest code wins**; `70`, `130`, and `141` stop the run immediately.

| Code | Name | Meaning |
|---|---|---|
| `0` | `OK` | Completed successfully (and no broken links in `--check` mode) |
| `1` | `BROKEN_LINKS` | Broken links found in `--check`/`--dry-run` mode |
| `2` | `USAGE` | Invalid or conflicting arguments, missing target, or `-o` is a file while the target is a folder |
| `3` | `NO_INPUT` | Target not found, not an `.html`/`.htm` file, or no HTML files in the folder |
| `4` | `READ_ERROR` | An HTML file could not be read or parsed (the other files are still processed) |
| `5` | `WRITE_ERROR` | A cleaned file, backup, or `-o` copy could not be written (originals are never left half-written) |
| `6` | `REPORT_ERROR` | The `--report` file could not be written |
| `7` | `UPDATE_ERROR` | `--update` failed (network error or `pip` failure) |
| `8` | `CONFIG_ERROR` | The language preference could not be saved (`--set-lang`) |
| `70` | `INTERNAL_ERROR` | Unexpected bug: run again with `AUTO_LINK_DEBUG=1` to print the traceback, and please report it |
| `130` | `INTERRUPTED` | Cancelled with `Ctrl+C` (pending checks are dropped) |
| `141` | `OUTPUT_CLOSED` | Standard output was closed early (for example `auto_link ... \| head`) |

> **Changed in this version:** read, write, and update failures used to exit with `1`. They now have their own codes (`4`, `5`, `7`), and running without a target exits with `2`.

---

## Architecture & Safety Guarantees

* **Site-wide concurrency & session pooling:** links from *all* scanned files are collected first and checked together on one shared `ThreadPoolExecutor`, so sites with many small pages still use every worker. Parsed pages are discarded between phases to keep memory bounded. Duplicate URLs are deduplicated across files, simultaneous requests for the same URL are merged into one, a bounded pool of `requests.Session` objects is reused, and per-host limits cap concurrent hits to the same server.
* **Smart detection & rate-limit safety:** sends lightweight `HEAD` requests first and falls back to a streamed `GET` when servers reject `HEAD`. Transient `502`/`503`/`504`, timeouts, and `429` responses are retried with bounded backoff. Persistent `429` responses are reported as **warnings** and are never modified or deleted. A malformed URL is reported as broken and never stops the run.
* **Encoding & backup integrity:** keeps the original file encoding (`UTF-8`, `UTF-8 BOM`, `<meta charset>`, `Windows-1252`, `Latin-1`) and line endings. Edited documents are serialized by BeautifulSoup (`html.parser`), so minor whitespace or HTML entity normalization may occur. Files are written atomically (temporary file + rename), and characters the encoding cannot represent are written as HTML character references (`&#8364;`) instead of `?`. `--in-place` always saves a new byte-exact backup first and aborts if that fails.
* **Automation & cross-platform ready:** disables ANSI colors when output is not a terminal or when `NO_COLOR` is set, configures UTF-8 console output on Windows, skips interactive prompts in non-interactive runs, and reports every failure type with a distinct exit code.

---

## Development & Testing

Install the development dependencies and run the offline test suite (it uses a local HTTP server, so no internet access is needed):

```bash
pip install -e ".[dev]"
pytest
```

Tests run locally only, so run `pytest` before every push.

---

## Repository Structure

```text
auto_link/
├── pyproject.toml           # Package metadata, dependencies, CLI entry point
├── auto_link.py             # Legacy v1.x --update migration shim and direct runner
├── LICENSE                  # MIT License
├── README.md                # Documentation (English)
├── README.es.md             # Documentation (Spanish)
├── src/auto_link/
│   ├── __init__.py          # Single-source package version and public API
│   ├── __main__.py          # `python -m auto_link` entry point
│   ├── checker.py           # Pooled HTTP checker, retries, exclusions, caching
│   ├── processor.py         # HTML parsing, srcset handling, site-wide checking, cleaning
│   ├── reporters.py         # JSON, CSV, and Markdown report exporters
│   ├── updater.py           # PEP 440 version checker and pip self-updater
│   ├── console.py           # Terminal ANSI and Windows UTF-8 setup
│   ├── i18n.py              # English/Spanish messages and saved language preference
│   ├── exit_codes.py        # ExitCode enum (one code per failure type)
│   ├── project.py           # Repository URLs (defined in one place)
│   └── cli.py               # Argument parser, error handling, and entry point
└── tests/
    ├── conftest.py          # Local HTTP test server fixture
    ├── test_checker.py      # Checker, retries, caching, and exclusions
    ├── test_processor.py    # Parsing, srcset, backups, encoding, and output
    ├── test_reporters.py    # JSON, CSV, and Markdown export
    ├── test_updater.py      # SemVer/PEP 440 updater and migration shim
    ├── test_i18n.py         # Language selection, persistence, and translations
    └── test_cli.py          # End-to-end CLI and exit codes
```

---

## License & Feedback

Released under the [MIT License](LICENSE).

| **Found auto_link useful?** | **Report an issue or suggest an improvement** |
|:---:|:---:|
| Support the project by giving it a star on GitHub:<br><br>[Star repository on GitHub](https://github.com/tokaiteio1993-1988/auto_link) | Browse existing discussions or open a new report:<br><br>[View Issues](https://github.com/tokaiteio1993-1988/auto_link/issues) \| [Open New Issue](https://github.com/tokaiteio1993-1988/auto_link/issues/new) |
