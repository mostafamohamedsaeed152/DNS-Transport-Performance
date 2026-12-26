"""Reading and cleaning user-supplied domain lists for the dashboard.

A dataset is a small table of the queries the dashboard should run. The user can
write it by hand or import a CSV/TXT file, so the input is untrusted and messy:
different separators, different column names, different capitalisation, duplicate
lines, and the occasional typo.

Everything in this module is pure Python with no network or Docker dependency, so
the rules can be unit-tested on their own (see tests/test_dataset.py). The server
calls `clean_dataset()` for every import, save, listing and run; the browser never
decides what a valid row is.

What is in this file, block by block:
  1. the rules          - name pattern, repeat limit, accepted headings and spellings
  2. reading a table    - sniff the separator, find the header, drop blank lines
  3. reading one row    - domain, then the three optional cells, each validated
  4. removing duplicates - keep deliberate variants, drop accidental repeats
  5. clean_dataset()    - the one function the server calls, tying the blocks together
"""
import csv
import io
import re

# ---- 1. the rules -------------------------------------------------------------------

# A DNS name: dot-separated labels of letters, digits, "_" and "-", up to 253
# characters, with an optional trailing dot. We validate against this instead of
# letting a bad name reach the resolver, where it would fail slowly.
NAME_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.?$")

# Upper bound for the "runs" column. It keeps a mistyped repeat count (20000, say)
# from turning into an hour-long run, and it matches the limit the API enforces.
RUNS_LIMIT = 1000

# Column headings we accept, so a file exported from Excel or written by hand still
# works. Comparison ignores case and punctuation, so "DNS Type", "dns_type" and
# "dnstype" all match.
ALIASES = {
    "domain": {"domain", "domain_name", "name", "query", "qname", "hostname", "host", "fqdn"},
    "runs": {"runs", "run", "repeats", "repetitions", "iterations", "tests", "queries", "count", "num_runs", "tests_per_domain"},
    "transport": {"transport", "dns_transport", "dns_type", "dnstype", "dns_protocol", "protocol", "resolver", "dns", "type", "test_type"},
    "mode": {"mode", "test_mode", "testmode", "cache_mode", "cachemode", "query_mode", "cold_warm", "coldwarm"},
}

# Accepted transport spellings, mapped to the four names the rest of the project
# uses. Both the protocol names and the shorthand students actually type are here.
TRANSPORTS = {
    "classic": "classic", "do53": "classic", "dns53": "classic", "udp": "classic", "plain": "classic",
    "dot": "dot", "dnsovertls": "dot", "tls": "dot",
    "doh": "doh", "dnsoverhttps": "doh", "https": "doh",
    "doq": "doq", "dnsoverquic": "doq", "quic": "doq",
}

# Accepted cold/warm spellings. "both" means "measure cold and warm", which is
# what an empty cell means too.
MODES = {"cold": "cold", "warm": "warm", "both": "both", "all": "both"}

# Pre-normalised alias lookup, built once at import time instead of on every cell.
_ALIAS_INDEX = {
    field: {re.sub(r"[^a-z0-9]", "", name) for name in names}
    for field, names in ALIASES.items()
}

# Column order a headerless file is read in: domain, runs, transport, mode.
POSITIONAL = {"domain": 0, "runs": 1, "transport": 2, "mode": 3}


# ---- 2. reading a table -------------------------------------------------------------

def _column_name(value):
    """Reduce a heading to lowercase letters and digits ("DNS Type" -> "dnstype")."""
    return re.sub(r"[^a-z0-9]", "", value.strip().lower())


def _header_map(row):
    """Map field name -> column index if the first row looks like a header.

    A header is recognised only when one of its cells names the domain column,
    because a domain is the one thing every dataset must have. Returns None for a
    headerless file, which is then read positionally.
    """
    found = {}
    for index, cell in enumerate(row):
        key = _column_name(cell)
        for field, names in _ALIAS_INDEX.items():
            if key in names and field not in found:
                found[field] = index
    return found if "domain" in found else None


def _separator(text):
    """Pick the CSV separator: comma, semicolon or tab, with comma as the fallback."""
    if not text.strip():
        return csv.excel
    try:
        return csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        return csv.excel  # inconsistent file: fall back to comma, the common case


def _read_table(text):
    """Split the text into data rows plus the columns to read them with.

    Returns (data_rows, columns, first_line). `first_line` is the line number the
    data starts on, so a reported row number matches what the user sees in the file.
    """
    raw_rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), _separator(text)))
    raw_rows = [row for row in raw_rows if any(cell.strip() for cell in row)]  # drop blank lines
    if not raw_rows:
        return [], None, 1

    columns = _header_map(raw_rows[0])
    if columns:
        return raw_rows[1:], columns, 2  # line 1 is the header, so data starts on line 2
    return raw_rows, dict(POSITIONAL), 1


# ---- 3. reading one row -------------------------------------------------------------

def _transport(value):
    """Normalise a transport cell; empty stays empty (= use the dashboard's choice)."""
    value = re.sub(r"[^a-z0-9]", "", value.strip().lower())
    if not value:
        return ""
    try:
        return TRANSPORTS[value]
    except KeyError:
        raise ValueError(f"unsupported transport {value!r}; use Do53, DoT, DoH, or DoQ") from None


def _mode(value):
    """Normalise a cold/warm cell; empty stays empty (= measure both)."""
    value = value.strip().lower()
    if not value:
        return ""
    try:
        return MODES[value]
    except KeyError:
        raise ValueError(f"unsupported mode {value!r}; use cold or warm") from None


def _cell(raw, columns, field):
    """Read one optional cell, or "" when the row is too short to have that column."""
    index = columns.get(field)
    return raw[index].strip() if index is not None and index < len(raw) else ""


def _domain(raw, columns):
    """Read and validate the domain cell, which every row must have."""
    domain = _cell(raw, columns, "domain").lower().rstrip(".")
    if not domain or not NAME_RE.fullmatch(domain):
        raise ValueError("invalid or empty domain")
    return domain


def _runs(raw, columns):
    """Read the repeat count; None when the file did not say, else 1..RUNS_LIMIT."""
    text = _cell(raw, columns, "runs")
    if not text:
        return None
    runs = int(text)
    if not 1 <= runs <= RUNS_LIMIT:
        raise ValueError(f"runs must be between 1 and {RUNS_LIMIT}")
    return runs


def _parse_row(raw, columns):
    """Turn one raw row into {domain, runs, transport, mode}; raises ValueError if bad."""
    transport_text, mode_text = _cell(raw, columns, "transport"), _cell(raw, columns, "mode")

    # Some files put cold/warm in a generic "type" column instead of a transport. If
    # the transport cell holds a mode word, treat it as one.
    if transport_text.lower() in MODES and not mode_text:
        mode_text, transport_text = transport_text, ""

    return {
        "domain": _domain(raw, columns),
        "runs": _runs(raw, columns),
        "transport": _transport(transport_text),
        "mode": _mode(mode_text),
    }


# ---- 4. removing duplicates ---------------------------------------------------------

def _variant_flags(rows):
    """Note, per (domain, runs) group, whether its rows disagree on transport or mode.

    A row that names a transport or mode is a deliberate variant and is kept next to
    its siblings; a row that leaves the field blank is only a duplicate when its
    siblings disagree on that field, in which case the blank one would silently mean
    "all of them" and should not be expanded.
    """
    groups = {}
    for row in rows:
        groups.setdefault((row["domain"], row["runs"]), []).append(row)

    flags = {}
    for key, group in groups.items():
        transports = {row["transport"] for row in group if row["transport"]}
        modes = {row["mode"] for row in group if row["mode"]}
        flags[key] = (len(transports) > 1, len(modes) > 1)
    return flags


def _identity(row, flags):
    """The key two rows must share to count as the same query.

    Inside a variant group the transport/mode value is part of the identity; outside
    one, it is noise from a repeated line.
    """
    varied_transport, varied_mode = flags[(row["domain"], row["runs"])]
    return (row["domain"], row["runs"],
            row["transport"] if varied_transport else "",
            row["mode"] if varied_mode else "")


def _dedupe(rows):
    """Drop repeated queries, keeping the copy of a row that says more.

    Returns (unique_rows, duplicates_removed), with the order the user wrote.
    """
    flags = _variant_flags(rows)
    unique, seen, removed = [], {}, 0

    for row in rows:
        varied_transport, varied_mode = flags[(row["domain"], row["runs"])]
        if (varied_transport and not row["transport"]) or (varied_mode and not row["mode"]):
            removed += 1
            continue

        key = _identity(row, flags)
        if key not in seen:
            seen[key] = len(unique)
            unique.append(row)
            continue

        # Same query twice: keep the copy that says more, and count the other one.
        removed += 1
        previous = unique[seen[key]]
        if sum(bool(row[field]) for field in ("transport", "mode")) > sum(
            bool(previous[field]) for field in ("transport", "mode")
        ):
            unique[seen[key]] = row

    return unique, removed


# ---- 5. the one function the server calls -------------------------------------------

def clean_dataset(text):
    """Turn imported text into validated, de-duplicated rows.

    Accepts CSV (comma, semicolon or tab separated) with optional headers, or a
    plain one-domain-per-line list. Returns:

        {"rows": [{domain, runs, transport, mode}, ...],
         "errors": ["row 7: ...", ...],
         "duplicates_removed": n}

    A bad row is reported and skipped; it never discards the good rows around it,
    so one typo cannot lose a whole file. `runs` is None when the file did not say,
    and transport/mode are "" when the file did not say, which the dashboard reads
    as "use the fallback controls".
    """
    data_rows, columns, first_line = _read_table(text)
    if columns is None:
        return {"rows": [], "errors": [], "duplicates_removed": 0}

    cleaned, errors = [], []
    for line, raw in enumerate(data_rows, start=first_line):
        try:
            cleaned.append(_parse_row(raw, columns))
        except (IndexError, ValueError) as exc:
            errors.append(f"row {line}: {exc}")

    unique, duplicates_removed = _dedupe(cleaned)
    return {"rows": unique, "errors": errors, "duplicates_removed": duplicates_removed}
