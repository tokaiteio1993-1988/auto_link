"""Process exit codes for the auto_link command line.

Each kind of failure has its own code so scripts can react precisely.
When several problems happen in one run, the highest code wins
(except INTERRUPTED and INTERNAL_ERROR, which stop the run immediately).
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    BROKEN_LINKS = 1      # --check / --dry-run found broken links
    USAGE = 2             # invalid or conflicting command-line arguments
    NO_INPUT = 3          # target not found, not HTML, or no HTML files in it
    READ_ERROR = 4        # an HTML file could not be read or parsed
    WRITE_ERROR = 5       # output file, backup, or copy could not be written
    REPORT_ERROR = 6      # the --report file could not be written
    UPDATE_ERROR = 7      # --update failed (network error or pip failure)
    CONFIG_ERROR = 8      # the language preference could not be saved
    INTERNAL_ERROR = 70   # unexpected bug (please report it)
    INTERRUPTED = 130     # cancelled with Ctrl+C
    OUTPUT_CLOSED = 141   # stdout was closed early (e.g. piped into `head`)
