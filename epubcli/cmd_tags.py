"""
epubcli/cmd_tags.py

  info PATH...   what each EPUB is: its metadata, cover and validation status
  set  PATH...   change metadata fields (-s Series=Dune -s series_index=2, --clear Description), saved in place
"""

from __future__ import annotations

import argparse
import os

from core.epub_metadata import EpubBook, EpubError
from core.validation_issue import STATUS_DRM
from redactor_common.cli import EXIT_OK, EXIT_PARTIAL, CliError, Output, add_common_options

from epubcli.fields import (
    CLI_FIELDS, DEFAULT_INFO_FIELDS, FIELD_NAMES, attr_for, normalize, parse_assignment, resolve_field,
)
from epubcli.files import add_path_arguments, collect, iter_books, skip_reason

LABELS = {attr: name for name, attr in CLI_FIELDS.items()}


# --- info ---------------------------------------------------------------------------


def add_info_parser(sub) -> None:
    parser = sub.add_parser("info", help="show what the EPUB files are", description="Show each book's metadata, cover and validation status.")
    add_path_arguments(parser)
    parser.add_argument("--fields", metavar="LIST", help="comma-separated fields to show (default: title, authors, series, series_index, year)")
    parser.add_argument("--all", action="store_true", help="show every field that has a value")
    add_common_options(parser)
    parser.set_defaults(handler=run_info)


def run_info(args: argparse.Namespace, out: Output) -> int:
    files = collect(args.paths, out, recurse=not args.no_recurse)
    wanted = FIELD_NAMES if args.all else (
        [resolve_field(name) for name in args.fields.split(",") if name.strip()] if args.fields else DEFAULT_INFO_FIELDS
    )
    failed = 0
    for index, book in enumerate(iter_books(files), start=1):
        out.progress(index, len(files), book.path)
        fields = {n: getattr(book.metadata, CLI_FIELDS[n], "") for n in wanted}
        fields = {n: v for n, v in fields.items() if (v or "").strip()}
        status = book.load_error or book.validation_status
        failed += bool(book.load_error)
        out.record({
            "path": book.path, "status": status, "has_cover": book.cover_bytes is not None,
            "issues": len(book.validation_issues), "fields": fields,
        })
        out.line(f"{book.path}  [{status}{', cover' if book.cover_bytes is not None else ', no cover'}]")
        for name, value in fields.items():
            out.line(f"  {name}: {value}")
    out.finish({"files": len(files), "failed": failed})
    return EXIT_PARTIAL if failed else EXIT_OK


# --- set ----------------------------------------------------------------------------


def add_set_parser(sub) -> None:
    parser = sub.add_parser(
        "set", help="change metadata fields",
        description="Set or empty metadata fields and save each EPUB in place (it overwrites the file and keeps no "
                    "copy; preview with -n). Several authors or genres are separated by \";\".",
    )
    add_path_arguments(parser)
    parser.add_argument("-s", "--set", dest="assignments", action="append", default=[], metavar="FIELD=VALUE",
                        help="set a field (repeat for several), e.g. -s Series=Dune -s series_index=2")
    parser.add_argument("--clear", action="append", default=[], metavar="FIELD", help="empty a field (repeatable)")
    parser.add_argument("-n", "--dry-run", action="store_true", help="show the changes, write nothing")
    add_common_options(parser)
    parser.set_defaults(handler=run_set)


def run_set(args: argparse.Namespace, out: Output) -> int:
    changes: dict[str, str] = {}
    for text in args.assignments:
        attr, value = parse_assignment(text)
        changes[attr] = value
    for name in args.clear:
        changes[attr_for(name)] = ""
    if not changes:
        raise CliError("nothing to change: give at least one -s FIELD=VALUE or --clear FIELD")

    files = collect(args.paths, out, recurse=not args.no_recurse)
    failed = 0
    for index, book in enumerate(iter_books(files), start=1):
        out.progress(index, len(files), book.path)
        row = {"path": book.path, "status": "", "changes": {}, "message": ""}
        reason = skip_reason(book)
        if reason:
            row["status"], row["message"] = "failed", reason
            failed += 1
        else:
            for attr, new in changes.items():
                old = getattr(book.metadata, attr, "") or ""
                if normalize(attr, old) != normalize(attr, new):
                    row["changes"][LABELS[attr]] = {"old": old, "new": new}
            refused = _not_storable(book, changes) if row["changes"] else []
            if not row["changes"]:
                row["status"] = "unchanged"
            elif refused:  # checked before anything is written, the same in a dry run as in a real one
                row["status"], row["not_stored"] = "failed", [LABELS[attr] for attr in refused]
                row["message"] = (
                    f"not changed: the EPUB cannot hold {', '.join(row['not_stored'])} "
                    f"(a series number needs a series, a month needs a year, a day needs a year and a month)"
                )
                failed += 1
            elif args.dry_run:
                row["status"] = "planned"
            else:
                row["status"] = _save(book, changes, row, out)
                failed += row["status"] == "failed"
        out.record(row)
        out.line(f"{row['status']:9} {book.path}" + (f"  ({row['message']})" if row["message"] else ""))
        for name, change in row["changes"].items():
            out.line(f"          {name}: {change['old']!r} -> {change['new']!r}")
    out.finish({"files": len(files), "failed": failed, "dry_run": args.dry_run})
    return EXIT_PARTIAL if failed else EXIT_OK


def _not_storable(book: EpubBook, changes: dict[str, str]) -> list[str]:
    """The changed fields the EPUB would not keep, judged on the values the book would have after the changes:
    a series number with no series, a month with no year, a day with no year or no month (the date is written
    as one dc:date, "2020-05-14", so a part with nothing before it is lost)."""
    def after(attr: str) -> str:
        return (changes[attr] if attr in changes else getattr(book.metadata, attr, "") or "").strip()

    rules = (
        ("series_index", ("series",)),
        ("pub_month", ("pub_year",)),
        ("pub_day", ("pub_year", "pub_month")),
    )
    return [
        attr for attr, needs in rules
        if attr in changes and after(attr) and not all(after(need) for need in needs)
    ]


def _save(book: EpubBook, changes: dict[str, str], row: dict, out: Output) -> str:
    """Saves the changes and reads the file back: a value the EPUB cannot hold (a series number without a series,
    a month without a year) is reported, not claimed as changed."""
    drm = book.validation_status == STATUS_DRM
    book.apply_metadata(changes)
    try:
        book.save()
    except (EpubError, OSError) as exc:
        row["message"] = str(book.save_error or exc)
        return "failed"
    if drm:  # allowed, but the user should know: the metadata was edited, the protected content was not touched
        note = "DRM-protected book: its metadata was changed anyway (the protected content is untouched)"
        row["message"] = note
        out.warn(f"{os.path.basename(book.path)}: {note}")
    after = EpubBook(book.path)
    if after.load_error:
        row["message"] = f"saved, but the file could not be read back: {after.load_error}"
        return "failed"
    not_stored = [
        LABELS[attr] for attr, new in changes.items()
        if normalize(attr, getattr(after.metadata, attr, "") or "") != normalize(attr, new)
    ]
    if not_stored:
        what = ", ".join(not_stored)
        row["message"] = f"saved, but not stored by the EPUB: {what} (a series number needs a series, a month or day needs a year)"
        row["not_stored"] = not_stored
        return "failed"
    return "changed"
