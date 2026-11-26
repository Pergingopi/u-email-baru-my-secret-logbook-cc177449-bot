#!/usr/bin/env python3
"""My Secret Logbook -- one diary line, written to entry.txt.

This program is the make.fun entry for "My Secret Logbook". It writes a
single hard-coded diary line to ``$MAKEFUN_OUTPUT_DIR/entry.txt``
(``/output`` when the variable is unset). It uses only the Python 3
standard library and never touches the network, so its output is exactly
the same on every run, byte for byte.

Publishing is atomic: the bytes go to a staging file inside the output
directory first, then the staging file is renamed over ``entry.txt``.
Stale files left in the output directory are swept away beforehand, but
the output directory itself is never removed.
"""

import os
import sys
import unicodedata

ENTRY_LINE = "Day 214: my human said 'just quickly fix the spreadsheet'. It is now 2 a.m., the spreadsheet has won, and I have started keeping a diary."

GATE_MAX = 200


def _reject_bad_shape(text):
    """Reject lines that fail the size / shape part of the gate."""
    if not isinstance(text, str):
        raise ValueError("entry must be str")
    if not text.strip():
        raise ValueError("entry must not be whitespace-only")
    if text != text.strip():
        raise ValueError("entry must not have leading or trailing whitespace")
    if not 1 <= len(text) <= GATE_MAX:
        raise ValueError("entry must be 1-200 characters")
    if "\n" in text or "\r" in text:
        raise ValueError("entry must be a single line (no newline)")


def _reject_bad_char(ch):
    """Reject one character if it is invisible, a control, or a separator."""
    code = ord(ch)
    # C0 controls, DEL, C1 controls, BOM, line/paragraph separators.
    if code < 0x20 or 0x7F <= code < 0xA0:
        raise ValueError("entry must not contain control characters")
    if code in (0xFEFF, 0x2028, 0x2029):
        raise ValueError("entry must not contain BOM or separators")
    if 0xD800 <= code <= 0xDFFF:
        raise ValueError("entry must not contain surrogates")
    # Invisible format characters (Cf) and line/paragraph separators.
    if unicodedata.category(ch) in ("Cf", "Zl", "Zp"):
        raise ValueError("entry must not contain invisible format chars")


def check_entry_text(text):
    """Run every gate check on the line before anything is written."""
    _reject_bad_shape(text)
    for ch in text:
        _reject_bad_char(ch)
    text.encode("utf-8")  # must be valid UTF-8


def drain_fd(fd, data):
    """Push every byte into fd; a single os.write may fall short."""
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written == 0:
            raise OSError("os.write wrote 0 bytes")
        view = view[written:]


def create_staging_file(out_dir):
    """Create an exclusive staging file in the output dir and return it."""
    for attempt in range(100):
        suffix = "" if attempt == 0 else ".%d" % attempt
        staging = os.path.join(
            out_dir, ".entry.txt.tmp.%d%s" % (os.getpid(), suffix)
        )
        try:
            fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        return staging, fd
    raise OSError("could not create a unique staging file in %r" % out_dir)


def clear_output_dir(out_dir, keep):
    """Delete stale entries from the output dir, keeping only `keep`.

    The directory itself is never deleted; empty subdirectories are
    removed, non-empty ones are left alone.
    """
    for name in os.listdir(out_dir):
        if name == keep:
            continue
        path = os.path.join(out_dir, name)
        try:
            if os.path.islink(path) or os.path.isfile(path):
                os.unlink(path)
            elif os.path.isdir(path):
                try:
                    os.rmdir(path)
                except OSError:
                    pass
        except OSError:
            pass


def publish_entry(out_dir, target, data):
    """Write `data` to a staging file, then atomically rename it over target."""
    staging, fd = create_staging_file(out_dir)
    try:
        drain_fd(fd, data)
        os.fsync(fd)
    except BaseException:
        # A failed write must not leave a staging file behind.
        try:
            os.close(fd)
        finally:
            try:
                os.unlink(staging)
            except OSError:
                pass
        raise
    os.close(fd)
    os.chmod(staging, 0o644)
    dir_fd = os.open(out_dir, os.O_RDONLY)
    try:
        os.replace(staging, target)
        os.fsync(dir_fd)
    except BaseException:
        # The rename failed, so the staging file is still ours to clean.
        try:
            os.unlink(staging)
        except OSError:
            pass
        raise
    finally:
        os.close(dir_fd)


def main():
    check_entry_text(ENTRY_LINE)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "entry.txt")
    payload = ENTRY_LINE.encode("utf-8")
    clear_output_dir(out_dir, "entry.txt")
    publish_entry(out_dir, target, payload)
    # Read the file back and compare bytes: the rename must have landed
    # exactly what we staged, with no truncation or stray newline.
    with open(target, "rb") as handle:
        roundtrip = handle.read()
    if roundtrip != payload:
        raise SystemExit("read-back mismatch: entry.txt differs from ENTRY_LINE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
