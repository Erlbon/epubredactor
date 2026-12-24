"""
gui/main_window.py

Top-level window. Layout mirrors mp3tag's classic 3-part feel:

  [ toolbar: add / remove / save / undo / search actions, filter box ]
  [ tag panel (left) | file table (right, most of the space) ]
  [ status bar: credit line (left)  ...  N books loaded (right) ]

Editing model:
  - Editing a cell directly in the table changes just that one book
    (handy for single one-off fixes).
  - Selecting multiple rows and using the Tag Panel's checkboxes +
    "Apply to N selected" stages the same value across all of them.
  - Nothing touches disk until you click Save. Save Changed overwrites
    originals; Save As Copies writes to a folder you choose so your
    originals are never touched.
  - Undo (last 50 changes) covers in-memory edits only -- see
    core/undo.py for why physical file operations (Rename/Export, Save)
    are deliberately excluded.

Row <-> book mapping: the table can be sorted by clicking any column
header (and columns can be dragged to reorder), both of which move rows
independent of self.books' list order. So a book is never looked up by
row index into self.books -- instead, each row's filename item carries a
direct reference to its EpubBook via Qt.ItemDataRole.UserRole (see
_book_for_row / _books_for_rows). That mapping travels with the item
regardless of where sorting/reordering puts the row.
"""

from __future__ import annotations

import copy
import mimetypes
import os
import sys
import traceback
import webbrowser

from PyQt6.QtCore import QItemSelection, QItemSelectionModel, QSize, Qt, QTimer
from PyQt6.QtGui import QActionGroup, QColor, QGuiApplication, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from core.epub_metadata import EpubBook, EpubError
from core import conversion_safety, crash_log, history
from redactor_common.gui.history_dialog import HistoryDialog
from core.fields import FIELDS, NUMERIC_FIELD_KEYS
from core.genres import add_genres
from core import perf_log
from core.languages import is_blank_or_unknown_language
from core.rename_pattern import DEFAULT_PATTERN, PLACEHOLDERS, placeholder_values, unique_path
from redactor_common.core.move_plan import execute_move
from redactor_common.core.rename_pattern import validate_filename_stem
from core.sigil_tools import DOWNLOAD_URL as SIGIL_DOWNLOAD_URL
from core.calibre_tools import find_install_dir as find_calibre_install_dir
from core.sigil_tools import SigilLaunchError, find_sigil, sigil_file_filter
from core.sigil_tools import open_in_sigil as launch_sigil
from core.version import APP_NAME, APP_REPO_URL, APP_VERSION, RELEASE_LABEL
from core import app_paths
from redactor_common.gui.update_controller import UpdateController
from redactor_common.core.error_summary import summarize_errors
from redactor_common.core.folder_refresh import find_new_files_in_loaded_folders
from redactor_common.core.os_utils import reveal_in_file_manager
from redactor_common.core.save_errors import describe_save_error
from redactor_common.core.undo import DEFAULT_MAX_ENTRIES, UndoManager
from redactor_common.gui.action_factory import make_action
from redactor_common.gui.folder_options import (
    add_include_subfolders_checkbox, attach_include_subfolders, include_subfolders_slot,
)
from redactor_common.gui.progress import ProgressReporter, run_busy, run_with_progress
from redactor_common.gui.settings_bundle_dialogs import export_settings, import_settings
from redactor_common.gui.sortable_table import NumericTableWidgetItem, suspend_sorting
from redactor_common.gui.path_column import PathTableWidgetItem, install_cell_copy
from redactor_common.core.path_column import PATH_KEY, PATH_LABEL

from gui import cover_quality
from redactor_common.gui.zoom_toolbar import TableZoomController
from redactor_common.gui.visible_rows import VisibleRowsWatcher
from redactor_common.core.rename_log import RenameLog
from redactor_common.gui.rename_undo import undo_last_rename
from core.app_paths import base_dir
from redactor_common.gui.move_runner import run_planned_moves
from redactor_common.core.path_parser import split_pattern_history
from redactor_common.gui.rename_pattern_dialog import RenamePatternDialog
from redactor_common.gui.redact_dialog import (
    RecipeEditorDialog,
    RedactResultsDialog,
    edit_recipe_menu_action,
    redact_menu_action,
)
from redactor_common.gui.redact_dialog import run_redact as run_redact_dialog
from redactor_common.gui.rename_single_file import rename_single_file as prompt_rename_single_file
from redactor_common.gui.async_hash_cache import AsyncHashCache
from redactor_common.gui.async_icon_cache import AsyncIconCache
from redactor_common.core import labels
from redactor_common.gui.command_palette import add_command_palette
from redactor_common.gui.menu_builder import MenuAction, MenuItems, Separator, Submenu
from redactor_common.gui.standard_menus import (
    AppMenu,
    StandardMenuSpec,
    build_standard_menu_bar,
    get_action_registry,
    look_up_submenu,
    remove_or_delete_action,
    set_apply_count,
    standard_edit_items,
    standard_file_items,
    standard_help_items,
    standard_tools_items,
    standard_view_items,
    with_aliases,
)
from redactor_common.gui.remove_or_delete import DELETE, REMOVE, ask_remove_or_delete
from redactor_common.gui.overwrite_review_dialog import resolve_overwrite_conflicts
from redactor_common.gui.colors import (
    DIRTY_COLOR, ERROR_COLOR, SAVE_FAILED_COLOR, DRM_COLOR, HIGHLIGHT_TEXT_COLOR,
    TABLE_SELECTION_STYLESHEET,
)
from redactor_common.gui.context_menu import show_table_context_menu
from redactor_common.core.table_settings import merge_column_order
from redactor_common.gui.column_menu import show_column_header_context_menu
from redactor_common.core.save_report import SaveReport, append_save_log, files_still_dirty, nothing_to_save_reason
from redactor_common.gui import crash_dialog
from redactor_common.gui.column_order import apply_column_order, visual_column_keys
from redactor_common.gui.collapsible_splitter import SplitterPaneCollapser
from redactor_common.gui import standard_shortcuts as shortcuts
from gui import app_settings
from gui import preferences
from redactor_common.gui.about_dialog import AboutDialog, ChangelogDialog, CreditsDialog
from redactor_common.core.version import REDACTOR_COMMON_REPO_URL, REDACTOR_COMMON_VERSION
from gui.author_clean_dialog import AuthorCleanDialog
from gui.author_sort_dialog import AuthorSortDialog
from gui.calibre_lookup_dialog import CalibreLookupDialog
from redactor_common.gui.case_conversion_dialog import CaseConversionDialog
from redactor_common.gui.column_settings_dialog import ColumnSettingsDialog
from gui.compress_images_dialog import CompressImagesDialog, format_size
from gui.content_scan_dialog import ContentScanDialog
from gui.genre_suggest_dialog import GenreSuggestDialog
from gui.cover_generator_dialog import CoverGeneratorDialog
from gui.cover_render import generate_cover_image
from core.ebook_convert import ANNOUNCED_SOURCE_EXTENSIONS
from gui.ebook_convert_dialog import EbookConvertDialog
from redactor_common.core.folder_discovery import find_by_extension
from redactor_common.core.temp_names import is_app_temp_name
from redactor_common.gui.convert_offer import YES as CONVERT_YES
from redactor_common.gui.convert_offer import offer_conversion, remembered_folders
from gui.filename_parse_dialog import FilenameParseDialog
from gui.google_books_dialog import GoogleBooksDialog
from gui.image_compress import recompress_jpeg
from redactor_common.gui.manage_list_dialog import ManageListDialog
from gui.manifest_dedupe_dialog import ManifestDedupeDialog
from core.redact_steps import (
    EpubCtx,
    RedactEnv,
    build_catalogue,
    pin_pattern_options,
    recipe_for_run,
    recipe_from_setting,
    recipe_to_setting,
    run_catalogue,
    save_finalize,
)
from core.toc_generate import stage_generated_toc_for
from gui.manifest_rebuild_dialog import ManifestRebuildDialog
from gui.missing_space_dialog import MissingSpaceDialog
from gui.page_headers_dialog import PageHeadersDialog
from gui.nav_repair_dialog import NavRepairDialog
from gui.toc_generate_dialog import TocGenerateDialog
from gui.isfdb_dialog import IsfdbDialog
from gui.open_library_dialog import OpenLibraryDialog
from gui.polish_book_dialog import PolishBookDialog
from gui.read_book_dialog import ReadBookDialog
from redactor_common.gui.search_replace_dialog import FILENAME_FIELD_KEY, SearchReplaceDialog
from gui.series_number_dialog import SeriesNumberDialog
from gui.send_to_ereader_dialog import SendToEreaderDialog
from gui.send_to_kobo_dialog import SendToKoboDialog
from gui.settings_adapter import EpubSettingsAdapter
from gui.strip_description_html_dialog import StripDescriptionHtmlDialog
from gui.tag_panel import TagPanel
from gui.validation_dialog import ValidationDialog

import importlib.util

from redactor_common.core.duplicates import JsonDismissStore
from redactor_common.core.trash import TrashError, move_to_trash
from redactor_common.gui.duplicates_dialog import run_find_duplicates
from core.epub_duplicates import COLUMNS as EPUB_DUPLICATE_COLUMNS, find_duplicate_groups

# Filename first, the shared Path column directly after it (redactor_common.core.path_column; was Path first).
FILENAME_COL = 0
PATH_COL = 1
STATUS_COL = 2
FIRST_FIELD_COL = 3
# Junk Cover is appended AFTER every FIELDS column, deliberately, rather
# than being inserted among the other fixed columns -- both column
# widths and hidden-columns are persisted keyed by logical index (see
# app_settings.load_column_widths/load_hidden_columns), so slotting a
# new column in earlier would shift every FIELDS column's saved index
# out from under existing users' settings on upgrade.
JUNK_COVER_COL = FIRST_FIELD_COL + len(FIELDS)
# Cover size (gui/cover_quality.py) -- appended after Junk Cover for the
# same saved-column-index reason.
COVER_SIZE_COL = JUNK_COVER_COL + 1
# Every column's stable key, in logical-column order -- what column
# widths/visibility are persisted by (see app_settings'
# load_hidden_column_keys()), so inserting a column later can't silently
# re-point a saved preference at the wrong column.
COLUMN_KEYS = ["filename", "path", "status", *[key for key, _label, _ml in FIELDS], "junk_cover", "cover_size"]
# Colors now live in redactor_common.gui.colors -- this project's own
# scheme became the shared standard (mp3/video had each picked their
# own row-tint/selection colors independently). See that module's
# docstring for the light-background/dark-text rationale. Junk Cover
# is purely a local, app-side flag (never written to the EPUB, no
# equivalent concept in the sibling projects), so its color stays local
# too rather than joining the shared palette.
STATUS_CELL_COLORS = {"OK": None, "ISSUES": DIRTY_COLOR, "DRM": DRM_COLOR, "INVALID": ERROR_COLOR}
JUNK_COVER_COLOR = QColor("#f3d9fa")  # soft magenta -- distinct from the shared status colors
COVER_ICON_SIZE = QSize(24, 32)
UNDO_MAX_ENTRIES = DEFAULT_MAX_ENTRIES  # the family's one undo depth (redactor_common.core.undo; 50 since 2026-11-05)
UNDO_PROGRESS_AFTER = 300  # an undo/redo snapshot or restore over this many books shows a progress dialog
CONTEXT_COVER_CHECK_MAX = 200  # above this many selected books the right-click menu does not fingerprint covers
ROW_REFLOW_PROGRESS_THRESHOLD = 1500  # re-fitting row heights over this many rows runs row by row under a dialog
LOAD_PROGRESS_THRESHOLD = 3  # don't bother with a progress dialog for a tiny batch
# Populating each row is much cheaper than loading a whole book from
# disk, so this threshold is deliberately much higher than the one
# above -- a progress dialog for a routine rebuild of a few dozen rows
# would just flicker in and out uselessly. Genuinely large libraries
# (thousands of rows) are where an uninterrupted rebuild loop can run
# long enough to look exactly like a frozen app with no feedback at all.
REBUILD_PROGRESS_THRESHOLD = 500
# Open in Sigil starts one Sigil process per book: confirm above a handful,
# refuse above a cap (5,000 selected books would start 5,000 processes).
SIGIL_CONFIRM_ABOVE = 5
SIGIL_MAX_BOOKS = 25
TAG_PANEL_COLLAPSED_WIDTH = 32  # slim strip, not zero -- keeps the panel's own toggle button reachable

IMAGE_FILE_FILTER = "Images (*.jpg *.jpeg *.png *.gif *.webp)"

# For redactor_common.gui.overwrite_review_dialog.resolve_overwrite_conflicts()'s
# per-field review table -- same name/shape as cbzredactor's own
# _FIELD_LABELS/_field_label, the project this was promoted from.
_FIELD_LABELS = {key: label for key, label, _multiline in FIELDS}



def _make_rename_log(path: str) -> RenameLog:
    """Every RenameLog this app builds: each recorded rename/move (and an
    undo of one) also moves the History journal's entries of that file
    along (core/history.on_files_moved; nothing while history is off)."""
    return RenameLog(path, on_move=history.on_files_moved)


def _rename_log() -> RenameLog:
    """The persistent log behind File > Undo Last Rename (redactor_common's
    core/rename_log.py), next to this app's settings."""
    return _make_rename_log(os.path.join(str(base_dir()), "epubredactor_rename_log.json"))

def _duplicates_dismissed_path() -> str:
    """Find Duplicates' "Not duplicates" decisions (redactor_common's
    JsonDismissStore), next to the settings. Deliberately not part of
    Export/Import Settings: it is review history, keyed by file content."""
    return os.path.join(str(base_dir()), "epubredactor_duplicates_dismissed.json")


def find_epubs(paths, recursive: bool = True) -> list[str]:
    """The .epub files among `paths` (files and folders; subfolders too when `recursive`), sorted and
    de-duplicated: redactor_common's find_by_extension. What a folder search finds is skipped when it is one of
    the family's own leftovers (a ".redact-orig.epub" backup, a hidden scratch copy...), so those never show up
    as books; a file named directly is taken as meant. Open Folder, a drop and Refresh List all use this."""
    return find_by_extension(paths, (".epub",), recursive, skip=is_app_temp_name)


def find_convertible_books(paths, recursive: bool = True) -> list[str]:
    """The e-books among `paths` that Calibre can convert to EPUB and Open Folder announces (MOBI, AZW3, FB2,
    LIT... see core.ebook_convert.ANNOUNCED_SOURCE_EXTENSIONS), the app's leftovers skipped as in find_epubs().

    A folder search also leaves out what was converted already: a file with an EPUB of its own name beside it
    ("Book.mobi" next to "Book.epub"), and everything inside the app's own "converted originals <date>" folders
    (the quarantined originals). Otherwise every Open Folder offered, or with Convert Automatically on did, the
    same conversions again. A file named directly is taken as meant."""
    folders = [os.path.abspath(os.fspath(p)) for p in paths if os.path.isdir(os.fspath(p))]
    found = find_by_extension(paths, ANNOUNCED_SOURCE_EXTENSIONS, recursive, skip=is_app_temp_name)
    return [path for path in found if not _already_converted(path, folders)]


def _already_converted(path: str, folders: list[str]) -> bool:
    """True for a file found by a folder search (under one of `folders`) that sits in a "converted originals ..."
    folder below that folder, or has "<stem>.epub" beside it."""
    under = [f for f in folders if os.path.normcase(path).startswith(os.path.normcase(os.path.join(f, "")))]
    if not under:
        return False  # named directly
    for folder in under:
        parts = os.path.relpath(os.path.dirname(path), folder).split(os.sep)
        if any(part.lower().startswith(conversion_safety.KIND_CONVERTED + " ") for part in parts):
            return True
    return os.path.isfile(os.path.splitext(path)[0] + ".epub")


def _declined_convert_folders():
    """Where the convert offer's "Don't ask again for this folder" is kept (the app's settings ini)."""
    return remembered_folders(app_settings.load_convert_offer_declined_folders,
                              app_settings.save_convert_offer_declined_folders)


def _field_label(key: str) -> str:
    return _FIELD_LABELS.get(key, key.replace("_", " ").title())


def _drop_keys(items: MenuItems, keys: set[str]) -> MenuItems:
    """Copies `items` without the actions whose key is in `keys`."""
    return [i for i in items if not (isinstance(i, MenuAction) and i.key in keys)]


def _tidy(items: MenuItems) -> MenuItems:
    """Removes leading, trailing and doubled separators left by _drop_keys."""
    out: MenuItems = []
    for item in items:
        if isinstance(item, Separator) and (not out or isinstance(out[-1], Separator)):
            continue
        out.append(item)
    while out and isinstance(out[-1], Separator):
        out.pop()
    return out


def resource_path(*parts: str) -> str:
    """Resolve a bundled asset path, working both when run from source
    and when packaged by PyInstaller (which unpacks assets into a temp
    dir referenced by sys._MEIPASS at runtime)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


class _LazyBusy:
    """A progress dialog for a loop the caller cannot hand over (UndoManager.push/undo/redo run the per-book loop
    inside redactor_common): the wrapped callables count their calls, and only once `after` books have been
    processed an indeterminate dialog appears and the event loop is pumped every few books, so a small undo
    never flashes a dialog and a huge one never looks frozen."""

    def __init__(self, parent, label: str, after: int = UNDO_PROGRESS_AFTER, pump_every: int = 25):
        self._parent, self._label, self._after, self._pump_every = parent, label, after, pump_every
        self._count = 0
        self._reporter = None

    def wrap(self, fn):
        def counted(*args):
            result = fn(*args)
            self._tick()
            return result
        return counted

    def _tick(self) -> None:
        self._count += 1
        if self._reporter is None and self._count == self._after:
            self._reporter = ProgressReporter(self._parent, 0, self._label, threshold=0, cancellable=False)
            dialog = self._reporter.dialog
            if dialog is not None:
                dialog.setRange(0, 0)  # busy indicator
            QApplication.processEvents()
        elif self._reporter is not None and self._count % self._pump_every == 0:
            QApplication.processEvents()

    def close(self) -> None:
        if self._reporter is not None:
            self._reporter.close()
            self._reporter = None


class BookTableWidget(QTableWidget):
    """QTableWidget with spreadsheet-style keyboard navigation:
    Tab/Shift+Tab move horizontally (wrapping to the next/previous row at
    the ends), Enter/Return moves down one row in the same column. Left
    to Qt's own defaults: plain arrow keys (already move the current
    cell), and editing behavior (double-click or F2 to start, which
    still auto-commits via the standard delegate when the current cell
    changes).

    (Viewport resizes for lazy cover loading are watched by
    redactor_common's VisibleRowsWatcher now -- this class no longer
    needs its own viewportResized signal.)"""

    # Columns whose cells must not be edited in place right now, and a
    # callback that tells the user why (see MainWindow._apply_text_overflow_mode:
    # a Description cell shows a flattened copy outside Wrap Text, and
    # editing it would save that flattened copy).
    locked_columns: frozenset = frozenset()
    on_locked_edit = None

    def edit(self, index, trigger=None, event=None):
        if trigger is None:
            return super().edit(index)
        if index.isValid() and index.column() in self.locked_columns:
            if self.on_locked_edit is not None and bool(self.editTriggers() & trigger):
                self.on_locked_edit()
            return False
        return super().edit(index, trigger, event)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        row, col = self.currentRow(), self.currentColumn()

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if row < self.rowCount() - 1:
                self.setCurrentCell(row + 1, col)
            event.accept()
            return

        if key == Qt.Key.Key_Tab:
            if col < self.columnCount() - 1:
                self.setCurrentCell(row, col + 1)
            elif row < self.rowCount() - 1:
                self.setCurrentCell(row + 1, 0)
            event.accept()
            return

        if key == Qt.Key.Key_Backtab:  # Shift+Tab
            if col > 0:
                self.setCurrentCell(row, col - 1)
            elif row > 0:
                self.setCurrentCell(row - 1, self.columnCount() - 1)
            event.accept()
            return

        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Applied first, before anything else below runs, so a session
        # that had this left on from before captures the very first
        # table rebuild too -- see core/perf_log.py and Settings ->
        # Enable Performance Logging.
        perf_log.set_enabled(app_settings.load_perf_logging_enabled())
        self.setWindowTitle(f"{APP_NAME} ({APP_VERSION})")
        self.resize(1280, 760)
        self._center_on_screen()
        icon_path = resource_path("assets", "icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.books: list[EpubBook] = []
        self._updating_table = False
        self._rebuilding_table = False  # see _on_selection_changed()
        self.undo_manager = UndoManager(max_entries=UNDO_MAX_ENTRIES)
        self._cover_icon_cache = AsyncIconCache(COVER_ICON_SIZE, parent=self)
        self._cover_icon_cache.icon_ready.connect(self._on_cover_icon_ready)
        # book -> its current FILENAME_COL QTableWidgetItem, rebuilt fresh
        # in _rebuild_table() and kept in sync by _populate_row() -- lets
        # _on_cover_icon_ready() apply an async decode result in O(1)
        # instead of _find_row_for_book()'s O(row count) scan. That scan
        # is fine for an occasional single-book lookup (still used by
        # _refresh_row_full()), but _on_cover_icon_ready() fires once PER
        # BOOK as each background decode completes -- for a large library
        # that's thousands of independent O(row count) scans in a burst
        # right after loading, an O(n^2) cost that dominated "Updating
        # list" time for anything but a small library.
        self._filename_item_by_book: dict[EpubBook, QTableWidgetItem] = {}
        self._perf_accum = perf_log.Accumulator()  # real one created fresh per rebuild; this is just a safe default
        self._cover_hash_cache = AsyncHashCache(parent=self)
        self._cover_hash_cache.hash_ready.connect(self._on_cover_hash_ready)
        # book -> its current JUNK_COVER_COL QTableWidgetItem -- same
        # reasoning and same lifecycle as _filename_item_by_book above,
        # for the same reason: computing a book's cover_hash (needed for
        # the Junk Cover check) is real SHA-256 work over the full cover
        # image, once per book, every table rebuild -- for a large
        # library with real cover art that was several real seconds of
        # synchronous hashing, found profiling a reported "Updating list
        # is still slow" regression after the O(n^2) row-lookup fix
        # above had already landed. AsyncHashCache moves the hash itself
        # off the main thread the same way AsyncIconCache already does
        # for cover decoding.
        self._junk_cover_item_by_book: dict[EpubBook, QTableWidgetItem] = {}
        # Cached in memory rather than re-reading app_settings on every
        # row paint (_populate_row runs once per book, potentially
        # thousands of times per rebuild) -- reloaded from disk only when
        # actually needed, at startup. Kept current afterward by
        # flag_selected_covers_as_junk/unflag_selected_covers_as_junk,
        # the only things that ever change it.
        self._junk_cover_hashes: set[str] = app_settings.load_junk_cover_hashes()

        self._build_ui()
        self.setAcceptDrops(True)
        self._refresh_status()
        self._restore_retry = None  # a QTimer once needed, see _restore_last_session_painted
        self._restore_waited = 0
        QTimer.singleShot(0, self._restore_last_session_painted)
        # _show_beta_warning is intentionally not scheduled for now: it
        # could steal focus from an "include subfolders?" prompt shown by
        # a startup action running around the same time, since both are
        # modal popups competing to grab attention right as the window
        # first appears. The method is left in place below in case this
        # notice comes back later, just not shown automatically.

    def _restore_last_session_painted(self, waited: int = 0) -> None:
        """Runs the session restore only once the window is on screen and has painted, and paints it again after.
        The restore goes through redactor_common's progress calls, which switch the whole window's painting off while
        they run (progress._InputBlock); started before the first paint (a timer of 0 ms can fire first) the window
        stayed white until it was resized (2026-10-18: seen with a saved session of books on D:). Waits up to
        about 2 s for the window to be visible."""
        if not self.isVisible() and waited < 40:
            # On a timer the window owns, so the retry dies with the window. A plain singleShot(lambda) kept a closed
            # window alive and ran its restore up to 2 s later, in whatever came next: in the tests a window never
            # shown restored a session into the following test's fake books, the TypeError escaped a timer slot and
            # PyQt aborted the run (the Linux release build failed on every release from 2026-10-18 to 2026-11-19).
            if self._restore_retry is None:
                self._restore_retry = QTimer(self)
                self._restore_retry.setSingleShot(True)
                self._restore_retry.timeout.connect(lambda: self._restore_last_session_painted(self._restore_waited))
            self._restore_waited = waited + 1
            self._restore_retry.start(50)
            return
        self.repaint()  # the first paint happens now, before anything switches painting off
        try:
            self._restore_last_session()
        finally:
            self.update()
            self.repaint()

    def _restore_last_session(self) -> None:
        """Reopens whatever was loaded when the app was last closed --
        deferred via QTimer.singleShot(0, ...) so it runs after the
        window is already visible, rather than delaying the window's own
        first paint while a potentially large session loads. Silently
        skips any remembered path that no longer exists (moved or
        deleted since last time) rather than showing it as a load-error
        row -- that's a different, more mundane situation than a file
        that exists but is actually corrupted."""
        remembered = app_settings.load_last_session_files()
        # One stat per remembered book (slow on a network share): off the GUI thread.
        existing = run_busy(
            self, "Checking last session's books...", lambda: [p for p in remembered if os.path.isfile(p)],
        ) if remembered else []
        if existing:
            self._load_paths(existing)
        missing_count = len(remembered) - len(existing)
        if missing_count:
            self.status.showMessage(
                f"{missing_count} book(s) from your last session could no longer be found "
                "and were skipped.",
                8000,
            )

    def _show_beta_warning(self) -> None:
        """Shown once per session, right after the window first appears
        (QTimer.singleShot(0, ...) defers it until the event loop is
        already running, so it pops up over an already-visible,
        already-positioned window rather than racing the window's own
        first paint)."""
        QMessageBox.warning(
            self, "Early Development Notice",
            "This program is in the early stages of development. Please take a "
            "copy of the files you are working with before you edit them. "
            "No guarantees.",
        )

    def _center_on_screen(self) -> None:
        """resize() alone only sets the window's size, not its position --
        without this, Windows' default placement can land the window
        noticeably off-center (often toward a corner) on startup, which
        is invisible once maximized since the window then just fills the
        screen regardless of where it started. Centering explicitly
        avoids depending on OS/window-manager placement behavior."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        frame = self.frameGeometry()
        frame.moveCenter(screen.availableGeometry().center())
        self.move(frame.topLeft())

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self.splitter)

        self.tag_panel = TagPanel(
            field_order_store=(app_settings.load_panel_field_order, app_settings.save_panel_field_order))
        # Deliberately low minimum -- lets the panel be dragged down to
        # a sliver, or fully collapsed (see toggle_tag_panel()) rather
        # than being locked to a wide fixed range.
        self.tag_panel.setMinimumWidth(24)
        self.tag_panel.setMaximumWidth(440)
        self.tag_panel.applyRequested.connect(self._apply_bulk_edit)
        self.tag_panel.isbnLookupRequested.connect(self.open_google_books_dialog)
        self.tag_panel.coverAddReplaceRequested.connect(self.on_cover_add_replace)
        self.tag_panel.coverGenerateRequested.connect(self.on_cover_generate)
        self.tag_panel.coverDeleteRequested.connect(self.on_cover_delete)
        self.tag_panel.coverToggleJunkRequested.connect(self.on_cover_toggle_junk)
        self.tag_panel.selectionCountChanged.connect(self._on_tag_panel_selection_count_changed)
        self.tag_panel.collapseToggleRequested.connect(self.toggle_tag_panel)
        self.splitter.addWidget(self.tag_panel)

        self.table = BookTableWidget()
        # Debounces row-height reflow while a column is being dragged --
        # sectionResized fires continuously during a drag, and
        # resizeRowsToContents() over the whole table on every single one
        # of those events would be wasteful (and janky) for a large
        # library. Restarted on every resize event; only actually fires
        # once resizing has paused for a moment. See _on_column_resized
        # and _reflow_table_rows below.
        self._row_reflow_timer = QTimer(self)
        self._row_reflow_timer.setSingleShot(True)
        self._row_reflow_timer.timeout.connect(self._reflow_table_rows)
        self._text_overflow_mode = app_settings.load_text_overflow_mode()
        headers = ["Filename", PATH_LABEL, "Status"] + [label for _key, label, _m in FIELDS] + ["Junk Cover", "Cover"]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionsMovable(True)  # drag headers to reorder columns
        self.table.horizontalHeader().sectionMoved.connect(self._on_columns_changed)

        # Restore any column widths saved from a previous session, keyed
        # by logical column index (stable across sessions regardless of
        # visual reordering or hiding). If there's nothing saved yet
        # (first ever run), _rebuild_table() auto-fits once on the first
        # real population instead -- see self._columns_sized below.
        saved_widths = app_settings.load_column_widths_by_key(COLUMN_KEYS)
        for key, width in saved_widths.items():
            if key in COLUMN_KEYS:
                self.table.setColumnWidth(COLUMN_KEYS.index(key), width)
        self._columns_sized = bool(saved_widths)
        self.table.horizontalHeader().sectionResized.connect(self._on_column_resized)

        # Restore hidden columns from a previous session too -- FILENAME_COL
        # is excluded defensively (it's the one column the UI never lets you
        # hide, see open_column_settings_dialog's `locked` set) even though
        # it should never end up in a saved hidden set in the first place.
        saved_hidden = app_settings.load_hidden_column_keys(COLUMN_KEYS)
        if not app_settings.path_column_seeded():
            # Once: a hidden Path column from before it was shared is un-hidden so that it is seen; after that
            # the user's own choice wins (redactor_common.core.path_column).
            saved_hidden = saved_hidden - {PATH_KEY}
            app_settings.save_hidden_column_keys(saved_hidden)
            app_settings.set_path_column_seeded()
        for key in saved_hidden:
            if key in COLUMN_KEYS and key != "filename":
                self.table.setColumnHidden(COLUMN_KEYS.index(key), True)

        # Restore the user's column order (by field key, so a column added in a later version slots in where the
        # default order puts it; nothing saved = the default order). Signals are blocked while moving.
        apply_column_order(
            self.table.horizontalHeader(),
            merge_column_order(app_settings.load_column_order(), COLUMN_KEYS),
            {key: i for i, key in enumerate(COLUMN_KEYS)},
        )

        self.table.verticalHeader().setVisible(True)  # row numbers, always positionally accurate
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setIconSize(COVER_ICON_SIZE)
        self.table.setSortingEnabled(True)  # click a header to sort by that column
        install_cell_copy(self.table)  # Ctrl+C: the current column of the selected rows (full path for Path)

        # Lazy cover-icon loading: _populate_row() only ever shows an
        # ALREADY-cached icon (see _apply_cached_cover_icon_only) and
        # never queues a decode itself -- for a large library, decoding
        # (or even just queueing a decode for) every book's cover
        # up front is real, avoidable work for the thousands of rows
        # never actually scrolled to. Instead, this timer -- restarted
        # (debounced) by scrolling, resizing, or re-sorting the table --
        # requests icons only for whatever's currently visible, plus a
        # small buffer. The watching part (scroll/resize/sort/row changes,
        # debounced, viewport + 15-row buffer) is redactor_common's
        # VisibleRowsWatcher, promoted from this window (2026-09-23) so
        # cbz's table covers use the same mechanism.
        self._visible_rows = VisibleRowsWatcher(self.table, self._load_icons_for_rows)

        self._apply_text_overflow_mode(self._text_overflow_mode)
        # Strong, theme-independent selection/current-cell indicators --
        # otherwise the default look can blend into our own custom row
        # colors (dirty/status highlighting) and make it hard to tell
        # where you clicked. Selection color takes priority over a row's
        # dirty/status color while selected; the current cell (relevant
        # for typing and Tab/Enter navigation) gets its own bright
        # outline so it's visible even within a selected row.
        self.table.setStyleSheet(TABLE_SELECTION_STYLESHEET)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_table_context_menu)
        self.table.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.horizontalHeader().customContextMenuRequested.connect(self._show_header_context_menu)
        self.splitter.addWidget(self.table)
        self.splitter.setCollapsible(0, True)  # dragging the handle by hand can still reach 0 width
        self.splitter.setCollapsible(1, False)  # the table itself should never fully vanish
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        self._panel_collapser = SplitterPaneCollapser(
            self.splitter, pane_index=0, collapsed_width=TAG_PANEL_COLLAPSED_WIDTH, default_width=340,
        )

        # Menu bar and toolbar are built after the widgets above, since
        # some of their actions (Apply) are wired directly to tag_panel.
        # Help > Check for Updates and the opt-in daily check (redactor_common's gui/update_controller.py).
        self.updates = UpdateController(self, APP_NAME, APP_VERSION, APP_REPO_URL, app_paths.updates_json_path())
        self._build_menu_bar()
        self._build_toolbar()
        self._on_columns_changed()  # initial sync; a no-op given the default column order
        self.updates.start_auto_check()  # nothing unless switched on in Preferences > Updates

        self.status = QStatusBar()
        self.setStatusBar(self.status)

        self.status_label = QLabel()
        self.status.addPermanentWidget(self.status_label)

    def _build_menu_bar(self) -> None:
        self._settings_adapter = EpubSettingsAdapter(COLUMN_KEYS, redetect=self._redetect_tools)
        # Built through redactor_common's standard menu skeleton (File, Edit,
        # View, Metadata, Repair, Send, Tools, Help): the shared items come
        # from the standard_*_items helpers with their canonical labels
        # (core/labels.py), and only what is specific to an ebook tool is
        # spelled out here. See the family menu-skeleton proposal (section C2).
        file_items = _tidy(_drop_keys(
            standard_file_items(
                open_files=self.add_files_dialog,
                open_folder=self.add_folder_dialog,
                include_subfolders=include_subfolders_slot(),
                import_and_convert=self.open_ebook_convert_dialog,
                # "Save Files" has always saved EVERY changed book (there is
                # no save-selected), so it is Save All here, not Save. The
                # helper's separate Save entry would be a dead duplicate.
                save_all=self.save_changed,
                save_as=self.save_as_copies,
                rename_file=self.rename_selected_file,
                undo_last_rename=self.undo_last_rename,
                # The dialog's modes are rename in place, export a copy and
                # Move into folders, hence "Rename / Export / Move".
                rename_export_move=self.open_rename_dialog,
                export_settings=self.export_settings,
                import_settings=self.import_settings,
                remove_from_list=self.remove_selected,
                clear_list=self.clear_list,
                delete_files=self.delete_files,
                exit_slot=self.close,
            ),
            {"save"},
        ))
        _at = next(
            (i for i, it in enumerate(file_items) if isinstance(it, MenuAction) and it.key == "rename_export_move"),
            None,
        )
        if _at is not None:
            file_items[_at + 1:_at + 1] = [
                Separator(), MenuAction("read_book", "Read Book…", self.open_read_book_dialog),
            ]

        edit_items = standard_edit_items(
            undo=self.on_undo,
            redo=self.on_redo,
            # Shared with the toolbar, so its dynamic "Apply to N Selected"
            # text and enabled state never drift apart (see set_apply_count).
            apply=self.tag_panel.apply_bulk_edit,
            # One click: the recipe's repairs and fill-ins on the selected
            # books (or all loaded, if none selected), each saved in place
            # with its original in the Recycle Bin. See redact_books().
            redact=self.redact_books,
            edit_redact_recipe=self.edit_redact_recipe,
            search_replace=self.open_search_replace_dialog,
            change_case=self.open_case_conversion_dialog,
            filter_list=self.focus_filter,
        )

        text_wrapping = Submenu(labels.TEXT_WRAPPING, [
            MenuAction(
                "text_wrap_mode_wrap", "&Wrap Text (grow row height)",
                lambda: self.set_text_overflow_mode("wrap"), checkable=True,
            ),
            MenuAction(
                "text_wrap_mode_ellipsis", "&Truncate with … (fixed row height)",
                lambda: self.set_text_overflow_mode("ellipsis"), checkable=True,
            ),
            MenuAction(
                "text_wrap_mode_clip", "&Clip, No … (fixed row height)",
                lambda: self.set_text_overflow_mode("clip"), checkable=True,
            ),
        ])
        view_items = standard_view_items(
            show_metadata_panel=self.toggle_tag_panel,
            # self.zoom is created with the toolbar, after this menu.
            zoom_in=lambda: self.zoom.zoom_in(),
            zoom_out=lambda: self.zoom.zoom_out(),
            reset_zoom=lambda: self.zoom.zoom_reset(),
            refresh_list=self.refresh_list,
            extra_view=[text_wrapping],
        )

        metadata_items = [
            MenuAction(
                "import_from_filename", labels.PARSE_FILENAME,
                self.open_filename_parse_dialog, shortcut=shortcuts.PARSE_FILENAME,
            ),
            MenuAction("import_file_content", "Scan File &Content…", self.open_content_scan_dialog),
            Separator(),
            look_up_submenu(self._look_up_entries("import_")),
            Separator(),
            MenuAction("suggest_genres", "Suggest &Genres…", self.open_genre_suggest_dialog),
            MenuAction("author_sort_convert", "Convert &Author Sort…", self.open_author_sort_dialog),
            MenuAction("number_series", "&Number Series…", self.open_series_number_dialog),
            Separator(),
            Submenu("C&over", [
                MenuAction(
                    "find_better_covers", "&Find Better Covers…", self.open_find_better_covers_dialog,
                ),
                MenuAction(
                    "generate_cover", "&Generate Cover from Metadata…", self.open_cover_generator_dialog,
                ),
                MenuAction(
                    "regenerate_junk_covers", "&Regenerate Junk Covers…",
                    self.open_regenerate_junk_covers_dialog,
                ),
                Separator(),
                MenuAction("flag_junk_cover", "Flag Cover as &Junk", self.flag_selected_covers_as_junk),
                MenuAction(
                    "unflag_junk_cover", "&Unflag Cover as Junk", self.unflag_selected_covers_as_junk,
                ),
            ]),
        ]

        # Repair: batch operations for books that arrive with structural or
        # metadata damage (most often old files that went through several
        # lossy format conversions).
        repair_items = [
            MenuAction("validate", labels.VALIDATE_AND_FIX, self.open_validation_dialog),
            MenuAction(
                "rebuild_manifest", "&Rebuild Manifest…", self.open_manifest_rebuild_dialog,
            ),
            MenuAction(
                "dedupe_manifest_ids", "&Deduplicate Manifest IDs…", self.open_manifest_dedupe_dialog,
            ),
            MenuAction("repair_navigation", "Repair &Navigation…", self.open_nav_repair_dialog),
            MenuAction(
                "find_duplicates", labels.FIND_DUPLICATES_ALT, self.find_duplicates,
                tooltip="Reviews all loaded books for the same book more than once. "
                        "Nothing is changed unless you choose an action.",
            ),
            Separator(),
            MenuAction(
                "generate_toc", "Generate &Table of Contents…", self.open_toc_generate_dialog,
            ),
            MenuAction("missing_space", "Detect &Missing Spaces…", self.open_missing_space_dialog),
            MenuAction(
                "page_headers", "Remove Running &Headers and Page Numbers…", self.open_page_headers_dialog,
                tooltip="For scanned books: removes the printed page headers and numbers that ended up in the text "
                        "and rejoins the sentences a page break cut in two. A book is listed only if a heading "
                        "repeats and the page numbers rise through the whole book.",
            ),
            MenuAction(
                "strip_description_html", "&Strip HTML from Description…",
                self.open_strip_description_html_dialog,
            ),
            MenuAction(
                "clean_authors", "Clean Up &Authors…", self.open_author_clean_dialog,
                tooltip="Tidies Author(s) and Author Sort: spacing, roles, duplicates, 'Last, First', "
                        "missing or disagreeing sort values. Guesses are listed unticked.",
            ),
            Separator(),
            MenuAction("polish_book", "&Polish Book…", self.open_polish_book_dialog),
            MenuAction(
                "compress_images_lossy", "&Compress Images…", self.open_compress_images_dialog,
            ),
            Separator(),
            MenuAction(
                "set_default_language", "Set &Blank Language to Default…",
                self.set_blank_languages_to_default,
            ),
        ]

        send_items = [
            MenuAction("send_to_kobo_usb", "Send to &Kobo (USB)…", self.open_send_to_kobo_dialog),
            MenuAction(
                "send_to_ereader", "Send to e&Reader (Wireless)…", self.open_send_to_ereader_dialog,
            ),
            MenuAction("open_sigil", "Open in &Sigil…", self.open_in_sigil),
        ]

        tools_items = standard_tools_items(
            preferences=self.open_preferences,
            app_settings=[
                MenuAction(
                    "open_library_settings", "Open Library &Database…",
                    self.open_open_library_settings_dialog,
                ),
                MenuAction("isfdb_settings", "&ISFDB Database…", self.open_isfdb_settings_dialog),
            ],
            columns=self.open_column_settings_dialog,
            genres=self.open_genre_settings_dialog,
            languages=self.open_language_settings_dialog,
            history=self.open_history_dialog,
        ) + [
            Separator(),
            MenuAction(
                "perf_logging", "Enable Performance &Logging",
                self.toggle_perf_logging, checkable=True,
                tooltip="Logs a timing breakdown of slow operations (table rebuilds, saves) "
                        "to a file next to the crash log, for diagnosing a slowdown that "
                        "doesn't reproduce on a smaller library.",
            ),
            MenuAction("open_perf_log", "&Open Performance Log…", self.open_perf_log_file),
        ]

        help_items = standard_help_items(
            APP_NAME, self.open_changelog_dialog, self.open_credits_dialog, self.open_about_dialog,
            updates_slot=self.updates.check_now,
        )

        spec = StandardMenuSpec(
            file=file_items,
            edit=edit_items,
            view=view_items,
            app_menus=[
                AppMenu(labels.MENU_METADATA, metadata_items),
                AppMenu(labels.MENU_REPAIR, repair_items),
                AppMenu(labels.MENU_SEND, send_items),
            ],
            tools=tools_items,
            help=help_items,
            # The Delete key asks Remove from List or Delete Files (Erlend, 2026-11-26): Remove from
            # List alone left the file on disk, which is not what most people expect from Delete.
            hidden=[remove_or_delete_action(self.on_delete_key)],
        )
        build_standard_menu_bar(self, spec)
        actions = get_action_registry(self)
        # Owner decision 2026-10-14: say where the files go. The shared label
        # is "&Delete Files…"; the lint only checks the canonical spelling of
        # an exact match, so this longer label passes it.
        actions["delete_files"].setText("&Delete Files (Recycle Bin)…")
        actions["delete_files"].setToolTip("Send the selected books' files to the Recycle Bin (Shift+Delete)")
        add_command_palette(self, actions)  # Ctrl+K, View > Command Palette…

        # Save All is Ctrl+S (the key everybody presses; owner, 2026-11-04)
        # and Ctrl+Shift+A (family key), set where save_act is picked up
        # below. Delete Files is Shift+Delete; the old F8 alias is gone.
        # F1 used to open About; F1 is Help contents everywhere else, so it is
        # simply unbound now (no alias: lint forbids F1 on About).

        # Back-compat: the rest of this file (toolbar, context menus)
        # references these as self.<x>_act attributes directly.
        self.load_files_act = actions["open_files"]
        self.load_folder_act = actions["open_folder"]
        self.include_subfolders_act = actions["include_subfolders"]
        attach_include_subfolders(
            actions["include_subfolders"], load=app_settings.load_include_subfolders, save=app_settings.save_include_subfolders,
        )
        self.save_act = actions["save_all"]  # saves every changed book, see above
        self.save_act.setShortcuts([QKeySequence(shortcuts.SAVE), QKeySequence(shortcuts.SAVE_ALL)])
        self.save_as_act = actions["save_as"]
        self.rename_file_act = actions["rename_file"]
        self.rename_files_act = actions["rename_export_move"]
        self.remove_files_act = actions["remove_from_list"]
        self.delete_files_act = actions["delete_files"]
        self.apply_bulk_edit_act = actions["apply"]
        set_apply_count(self.apply_bulk_edit_act, 0)
        self.redact_act = actions["redact"]
        self.undo_act = actions["undo"]
        self.undo_act.setEnabled(False)
        self.redo_act = actions["redo"]
        self.redo_act.setEnabled(False)
        self.show_panel_act = actions["show_metadata_panel"]
        self.show_panel_act.setChecked(True)
        self.set_default_language_act = actions["set_default_language"]
        self._update_blank_language_default_action_state()

        # Mutually exclusive radio-style trio for the Text Wrapping
        # submenu, checked to match whatever mode _build_ui already
        # applied to the table from saved settings.
        text_wrap_group = QActionGroup(self)
        text_wrap_group.setExclusive(True)
        for mode, key in (
            ("wrap", "text_wrap_mode_wrap"),
            ("ellipsis", "text_wrap_mode_ellipsis"),
            ("clip", "text_wrap_mode_clip"),
        ):
            act = actions[key]
            text_wrap_group.addAction(act)
            act.setChecked(mode == self._text_overflow_mode)

        self.perf_logging_act = actions["perf_logging"]
        self.perf_logging_act.setChecked(perf_log.is_enabled())

    def _look_up_entries(self, key_prefix: str = "") -> list[MenuAction]:
        """The online sources of Look Up (menu bar and context menu share them)."""
        return [
            MenuAction(f"{key_prefix}google_books", "&Google Books…", self.open_google_books_dialog),
            MenuAction(f"{key_prefix}open_library", "&Open Library…", self.open_open_library_dialog),
            MenuAction(
                f"{key_prefix}open_library_local", "Open Library (&Local Database)…",
                self.open_open_library_local_dialog,
            ),
            MenuAction(f"{key_prefix}isfdb_local", "&ISFDB (Local Database)…", self.open_isfdb_dialog),
            MenuAction(f"{key_prefix}calibre", "&Calibre…", self.open_calibre_lookup_dialog),
        ]

    def focus_filter(self) -> None:
        """Edit > Filter List (Ctrl+F): focuses the toolbar filter box."""
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def _build_toolbar(self) -> None:
        """Slim toolbar: just the handful of most-frequent actions,
        sharing QAction instances with the menu bar above so nothing
        drifts out of sync between the two. Everything else lives in the
        menu bar only."""
        toolbar = QToolBar("Main")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        toolbar.addAction(self.load_files_act)
        toolbar.addAction(self.load_folder_act)
        # Mirrors File > Include Subfolders both ways; the saving stays with that action (one saved setting).
        self.include_subfolders_box = add_include_subfolders_checkbox(toolbar, self.include_subfolders_act)
        toolbar.addSeparator()
        toolbar.addAction(self.save_act)
        toolbar.addSeparator()
        toolbar.addAction(self.apply_bulk_edit_act)
        toolbar.addAction(self.redact_act)
        # Redact is the headline action: bold so it stands out in the row.
        redact_button = toolbar.widgetForAction(self.redact_act)
        if redact_button is not None:
            redact_button.setStyleSheet("font-weight: bold;")
        toolbar.addSeparator()
        toolbar.addAction(self.undo_act)
        toolbar.addAction(self.redo_act)
        toolbar.addSeparator()

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter by filename or title…")
        self.filter_edit.setMaximumWidth(300)
        self.filter_edit.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.filter_edit)

        # Everything added after an Expanding-policy spacer widget gets
        # pushed to the far right of the toolbar.
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)

        toggle_panel_act = make_action(self, "Panel", self.toggle_tag_panel)
        toggle_panel_act.setToolTip("Minimize or restore the bulk-edit panel")
        toolbar.addAction(toggle_panel_act)
        toolbar.addSeparator()

        # +/- table font zoom -- redactor_common's TableZoomController,
        # which was extracted from this app's own version (2026-09-23 it
        # replaced the original copy here).
        self.zoom = TableZoomController(self.table, parent=self)
        # View > Zoom In/Out own Ctrl++ / Ctrl+- now. The +/- buttons were
        # built from the same StandardKey bindings, which would make the keys
        # ambiguous, so the menu actions take over every binding the buttons
        # had (e.g. Ctrl+= where the platform lists it) and the buttons keep
        # only their click.
        registry = get_action_registry(self)
        for menu_key, button in (("zoom_in", self.zoom.zoom_in_action), ("zoom_out", self.zoom.zoom_out_action)):
            with_aliases(registry[menu_key], *[s.toString() for s in button.shortcuts()])
            button.setShortcuts([])
        toolbar.addAction(self.zoom.zoom_out_action)
        toolbar.addWidget(self.zoom.label)
        toolbar.addAction(self.zoom.zoom_in_action)

    # ------------------------------------------------------------------
    # Bulk-edit panel: toolbar Apply, collapse/restore, field sync
    # ------------------------------------------------------------------

    def _on_tag_panel_selection_count_changed(self, count: int) -> None:
        set_apply_count(self.apply_bulk_edit_act, count)

    def toggle_tag_panel(self) -> None:
        """Collapses the bulk-edit panel to a slim strip (not all the way
        to zero -- its own toggle button lives inside the panel, see
        TagPanel._build_ui(), so collapsing to nothing would take the
        only way to bring it back with it), or restores it to its last
        width. Also reachable via the toolbar's "Panel" button, and via
        dragging the splitter handle by hand. Resize logic itself lives
        in redactor_common's SplitterPaneCollapser -- shared with video.
        """
        self._panel_collapser.toggle()
        self._sync_tag_panel_collapsed_indicator()

    def _on_splitter_moved(self, _pos, _index) -> None:
        """Keeps the panel's own toggle-button glyph in sync when the
        user drags the splitter handle by hand, not just when they use
        the button/toolbar action."""
        self._sync_tag_panel_collapsed_indicator()

    def _sync_tag_panel_collapsed_indicator(self) -> None:
        self.tag_panel.set_collapsed_indicator(self._panel_collapser.is_collapsed())
        show_panel_act = getattr(self, "show_panel_act", None)  # View > Show Metadata Panel
        if show_panel_act is not None:
            show_panel_act.setChecked(not self._panel_collapser.is_collapsed())

    def _visible_ordered_field_keys(self) -> list[str]:
        """The bulk-edit field keys, filtered to visible table columns
        and ordered to match the table's current (possibly
        drag-reordered) left-to-right column order."""
        header = self.table.horizontalHeader()
        result = []
        for visual_index in range(self.table.columnCount()):
            logical_index = header.logicalIndex(visual_index)
            if logical_index < FIRST_FIELD_COL or self.table.isColumnHidden(logical_index):
                continue
            field_index = logical_index - FIRST_FIELD_COL
            if 0 <= field_index < len(FIELDS):
                result.append(FIELDS[field_index][0])
        return result

    def _on_columns_changed(self, *_args) -> None:
        """Keeps the bulk-edit panel's fields in sync with the table's
        column visibility and order -- called after Add/Remove Columns
        is applied, and whenever a column header is dragged to a new
        position. *_args absorbs QHeaderView.sectionMoved's (logical,
        old_visual, new_visual) arguments, which aren't needed here.
        Also persists the current hidden-columns set, so a column you've
        hidden stays hidden next time you open the app -- previously
        only column widths were remembered, not visibility, so every
        restart quietly showed every column again regardless of what
        you'd hidden last time."""
        self.tag_panel.set_visible_fields(self._visible_ordered_field_keys())
        hidden = {COLUMN_KEYS[i] for i in range(self.table.columnCount()) if self.table.isColumnHidden(i)}
        app_settings.save_hidden_column_keys(hidden)
        order = visual_column_keys(self.table.horizontalHeader(), COLUMN_KEYS)
        if order != COLUMN_KEYS or app_settings.load_column_order():
            app_settings.save_column_order(order)  # an untouched default order is not written down

    # ------------------------------------------------------------------
    # Right-click context menus
    # ------------------------------------------------------------------

    def _context_menu_items(self, books: list[EpubBook]) -> MenuItems:
        """The app-specific rows of the table's right-click menu, after the
        shared Open in Default App / Open Containing Folder / Copy Path:
        rename | Look Up | Organize | Cover | Redact, repair, send | remove."""
        items: MenuItems = [Separator()]
        if len(books) == 1 and not books[0].load_error:
            # Reuses the actual File-menu QAction (F2) rather than
            # building a fresh one -- same object, so this shows the
            # real shortcut hint and can never drift out of sync
            # with it. Only offered for a single book -- renaming
            # several to the same name doesn't make sense. Distinct
            # from "Rename / Export / Move…" under Organize (the
            # pattern-based batch tool) -- this is the quick, direct
            # fix for one typo at a time.
            items.extend([self.rename_file_act, Separator()])
        items.append(look_up_submenu(self._look_up_entries()))
        if len(books) == 1 and not books[0].load_error:
            items.append(MenuAction("read_book", "Read Book…", self.open_read_book_dialog))
        items.append(Submenu("Organize", [
            self.rename_files_act,
            # The same dialog (with its preview) as Metadata > Number Series.
            MenuAction("number_series", "Number Series…", self.open_series_number_dialog),
        ]))
        cover_items: MenuItems = [
            MenuAction("find_better_covers", "Find Better Covers…", self.open_find_better_covers_dialog),
        ]
        if len(books) > CONTEXT_COVER_CHECK_MAX:
            # Deciding which of Flag / Unflag applies means fingerprinting every selected cover (unzip + decode
            # each one): thousands of those would freeze the menu for minutes. Offer both; each action skips
            # the books it does not apply to.
            show_flag, show_unflag = True, True
        else:
            books_with_covers = [b for b in books if b.cover_hash is not None]
            show_flag = any(not self._book_is_junk_cover(b) for b in books_with_covers)
            show_unflag = any(self._book_is_junk_cover(b) for b in books_with_covers)
        if show_flag:
            cover_items.append(MenuAction(
                "flag_junk_cover", "Flag Cover as Junk", self.flag_selected_covers_as_junk,
            ))
        if show_unflag:
            cover_items.append(MenuAction(
                "unflag_junk_cover", "Unflag Cover as Junk", self.unflag_selected_covers_as_junk,
            ))
        items.append(Submenu("Cover", cover_items))
        items.append(Separator())
        items.append(self.redact_act)
        items.append(MenuAction("validate", "Validate and Fix…", self.open_validation_dialog))
        items.append(MenuAction("open_sigil", "Open in Sigil…", self.open_in_sigil))
        items.append(Submenu("Send to", [
            MenuAction("send_kobo", "Kobo (USB)…", self.open_send_to_kobo_dialog),
            MenuAction("send_ereader", "eReader (Wireless)…", self.open_send_to_ereader_dialog),
        ]))
        items.append(Separator())
        items.append(self.delete_files_act)  # Remove from List: File menu only (the Delete key asks which)
        return items

    def _show_table_context_menu(self, pos) -> None:
        # Selection-fix, and the generic Open Containing Folder/Copy Path
        # actions, are handled by the shared helper -- see its docstring.
        # A typed-in, not yet applied panel edit belongs to the selection as it is now and counts as an unsaved
        # change in "Save Selected (N)", as it does for Save All.
        self.tag_panel.apply_bulk_edit()
        show_table_context_menu(
            self, self.table, pos,
            get_selected_items=self._currently_selected_books,
            get_path=lambda book: book.path,
            extra_items=self._context_menu_items,
            save_selected=self.save_selected_books,
            is_dirty=lambda book: book.dirty and not book.load_error and not book.save_error,
        )

    # ------------------------------------------------------------------
    # Open with Sigil
    # ------------------------------------------------------------------

    def open_read_book_dialog(self) -> None:
        """File > Read Book…: the selected book's text in a reader window."""
        books = self._currently_selected_books()
        if len(books) != 1 or books[0].load_error:
            QMessageBox.information(self, "Read Book", "Select a single book to read.")
            return
        ReadBookDialog(books[0], self).exec()

    def open_in_sigil(self) -> None:
        books = self._currently_selected_books()
        if not books:
            QMessageBox.information(
                self, "No books selected", "Select the book(s) to open in Sigil first."
            )
            return
        # Each book is its own Sigil process: a big selection would start
        # hundreds of editor windows. Ask above a handful, refuse above a cap.
        if len(books) > SIGIL_MAX_BOOKS:
            QMessageBox.information(
                self, "Too many books for Sigil",
                f"{len(books)} books are selected. Open in Sigil starts one Sigil window per book, "
                f"so it opens at most {SIGIL_MAX_BOOKS} at a time. Select fewer books and try again.",
            )
            return
        if len(books) > SIGIL_CONFIRM_ABOVE:
            reply = QMessageBox.question(
                self, "Open in Sigil",
                f"Open {len(books)} books in Sigil? Each one opens in its own Sigil window.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        dirty_books = [b for b in books if b.dirty]
        if dirty_books:
            reply = QMessageBox.question(
                self, "Unsaved changes",
                f"{len(dirty_books)} of the selected book(s) have unsaved changes in this app. "
                "Sigil opens the file as it is on disk, without those changes. If you save in both "
                "programs, the last save overwrites the other.\n\n"
                "Open in Sigil anyway? To save first (recommended), choose No, then File > Save All.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        sigil_path = find_sigil(configured_path=app_settings.load_sigil_path())
        if sigil_path is None:
            self._prompt_for_sigil(books)
            return

        self._launch_sigil_for(sigil_path, books)

    def _launch_sigil_for(self, sigil_path: str, books: list[EpubBook]) -> None:
        errors = []
        for book in books:
            try:
                launch_sigil(sigil_path, book.path)
            except SigilLaunchError as exc:
                errors.append(f"{os.path.basename(book.path)}: {exc}")
        if errors:
            QMessageBox.warning(self, "Could not open in Sigil", summarize_errors(errors))

    def _prompt_for_sigil(self, books: list[EpubBook]) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Sigil Not Found")
        box.setText(
            "Couldn't find Sigil (a free, open-source EPUB editor) on this system -- it can "
            "fix some structural issues this app can't.\n\n"
            "If you already have it installed, click \"Locate Sigil…\" and point to sigil.exe "
            "(this only needs doing once). If you don't have it, it's free -- click "
            "\"Download Sigil…\"."
        )
        locate_btn = box.addButton("Locate Sigil…", QMessageBox.ButtonRole.ActionRole)
        download_btn = box.addButton("Download Sigil…", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()

        clicked = box.clickedButton()
        if clicked == locate_btn:
            self._browse_for_sigil(books)
        elif clicked == download_btn:
            webbrowser.open(SIGIL_DOWNLOAD_URL)

    def _browse_for_sigil(self, books: list[EpubBook]) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Locate Sigil", "", sigil_file_filter())
        if not path:
            return
        app_settings.save_sigil_path(path)
        sigil_path = find_sigil(configured_path=app_settings.load_sigil_path())
        if sigil_path:
            self._launch_sigil_for(sigil_path, books)

    # ------------------------------------------------------------------

    def _show_header_context_menu(self, pos) -> None:
        # Still index-keyed (this project's column-hiding predates
        # core/table_settings.py's field-name scheme, and hasn't been
        # migrated onto it) -- show_column_header_context_menu's keys are
        # untyped for exactly this case, see its module docstring.
        column_order = [i for i in range(self.table.columnCount()) if i != FILENAME_COL]
        label_lookup = {
            i: self.table.horizontalHeaderItem(i).text() for i in column_order
        }
        hidden = {i for i in range(self.table.columnCount()) if self.table.isColumnHidden(i)}

        show_column_header_context_menu(
            self, self.table, pos,
            column_order=column_order,
            label_lookup=label_lookup,
            protected_columns=frozenset({FILENAME_COL}),
            hidden_fields=hidden,
            is_visible=lambda i, hidden_set: i not in hidden_set,
            on_toggle=lambda i, checked: self._set_column_visible(i, checked),
            open_column_settings_dialog=self.open_column_settings_dialog,
        )

    def _set_column_visible(self, logical_index: int, visible: bool) -> None:
        self.table.setColumnHidden(logical_index, not visible)
        self._on_columns_changed()

    # ------------------------------------------------------------------
    # Row <-> book mapping (sort-safe: see module docstring)
    # ------------------------------------------------------------------

    def _book_for_row(self, row: int) -> EpubBook | None:
        item = self.table.item(row, FILENAME_COL)
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _selected_rows(self) -> list[int]:
        return sorted({idx.row() for idx in self.table.selectedIndexes()})

    def _books_for_rows(self, rows: list[int], exclude_errors: bool = True) -> list[EpubBook]:
        result = []
        for r in rows:
            book = self._book_for_row(r)
            if book is None:
                continue
            if exclude_errors and book.load_error:
                continue
            result.append(book)
        return result

    def _currently_selected_books(self) -> list[EpubBook]:
        return self._books_for_rows(self._selected_rows(), exclude_errors=True)

    def _selection_or_all_books(self) -> list[EpubBook]:
        """Currently selected rows' books, or every loaded (non-error) book
        if nothing is selected. Shared by actions that operate on 'the
        current working set': rename/export, Google Books lookup, search/replace.

        With the filter on, "every book" means the books the filter shows:
        a tool never runs on rows the user cannot see."""
        selected = self._currently_selected_books()
        return selected if selected else self._visible_books()

    def _visible_books(self) -> list[EpubBook]:
        """Every loaded (non-error) book, or with the filter on only those
        whose rows it shows (in list order). Says so in the status bar when
        the filter leaves books out."""
        books = [b for b in self.books if not b.load_error]
        filter_edit = getattr(self, "filter_edit", None)
        if filter_edit is None or not filter_edit.text().strip():
            return books
        hidden = set()
        for row in range(self.table.rowCount()):
            if self.table.isRowHidden(row):
                book = self._book_for_row(row)
                if book is not None:
                    hidden.add(id(book))
        visible = [b for b in books if id(b) not in hidden]
        if len(visible) < len(books):
            self.status.showMessage(
                f"Nothing selected: working on the {len(visible)} book(s) the filter shows "
                f"({len(books) - len(visible)} hidden by the filter are left alone).", 10000,
            )
        return visible

    def _find_row_for_book(self, book: EpubBook) -> int | None:
        for row in range(self.table.rowCount()):
            if self._book_for_row(row) is book:
                return row
        return None

    def _rows_by_book(self) -> dict[EpubBook, int]:
        """A book -> row-index map covering every row currently in the
        table, built once in O(row count). Prefer this over repeated
        _find_row_for_book() calls when looking up MANY books at once
        (restoring a multi-book selection, refreshing several rows
        after a bulk edit) -- each _find_row_for_book() call scans the
        whole table on its own, so looking up N books that way costs
        O(N * row count) instead of the O(row count) this takes to
        build, plus O(1) per lookup after that. Difference is
        negligible for a handful of books, but genuinely matters once a
        large library is fully selected before an operation like Save
        -- that was quietly making saving feel much slower than it
        needed to be for exactly that case. For a single book,
        _find_row_for_book() alone is simpler and just as fast."""
        result: dict[EpubBook, int] = {}
        for row in range(self.table.rowCount()):
            book = self._book_for_row(row)
            if book is not None and book not in result:
                # First occurrence wins, matching _find_row_for_book()'s
                # own behavior exactly -- shouldn't matter in practice
                # (each book should only ever occupy one row), but keeps
                # this a drop-in equivalent rather than a subtly
                # different one for that edge case.
                result[book] = row
        return result

    def _refresh_row_full(self, book: EpubBook) -> None:
        """Re-sync every displayed cell (path, filename, fields, status,
        cover icon, dirty style) for one book's current row from its
        actual current state. Used after operations that change several
        things at once (or come from Undo) rather than one -- avoids a
        full table rebuild, which would lose the current selection and
        sort order.

        For refreshing MANY books at once, use _refresh_rows_full()
        instead -- this re-derives its row via _find_row_for_book()'s
        O(row count) scan on every call, which is fine for the
        occasional single-book refresh this is designed for, but
        becomes an O(n^2) cost called once per book in a loop over a
        large batch (the exact shape of bug _on_cover_icon_ready() had
        before it was fixed to use a cached book->item lookup instead --
        found here the same way, profiling a reported freeze)."""
        row = self._find_row_for_book(book)
        if row is None:
            return
        was_updating = self._updating_table
        self._updating_table = True
        with suspend_sorting(self.table):
            self._refresh_row_cells(row, book)
        self._updating_table = was_updating

    def _refresh_rows_full(self, books: list[EpubBook]) -> None:
        """Bulk version of _refresh_row_full(): refreshes every book in
        `books`' row in O(len(books) + row count) total, by building the
        book->row map ONCE via _rows_by_book() rather than paying
        _find_row_for_book()'s O(row count) scan again for every single
        book. Prefer this over a loop of _refresh_row_full() calls
        whenever `books` could be a large batch (not just one or two) --
        see its own docstring."""
        if not books:
            return
        was_updating = self._updating_table
        self._updating_table = True
        with suspend_sorting(self.table):
            rows_by_book = self._rows_by_book()

            def _refresh(book: EpubBook, _i: int) -> None:
                row = rows_by_book.get(book)
                if row is not None:
                    self._refresh_row_cells(row, book)

            # A whole library (Undo of a bulk edit, a lookup on everything)
            # can be thousands of rows: same dialog as a table rebuild.
            run_with_progress(
                self, books, _refresh, "Updating list…",
                threshold=REBUILD_PROGRESS_THRESHOLD, cancellable=False, update_every=50,
            )
        self._updating_table = was_updating

    def _refresh_row_cells(self, row: int, book: EpubBook) -> None:
        """The actual per-row refresh logic shared by _refresh_row_full()
        and _refresh_rows_full() -- assumes the caller already knows
        `row` and has set up the _updating_table guard (without it, each
        item.setText() below would itself fire _on_item_changed, which
        unconditionally pushes to the undo stack -- turning one refresh
        into a cascade of bogus undo entries for every field column)."""
        path_item = self.table.item(row, PATH_COL)
        if isinstance(path_item, PathTableWidgetItem):
            path_item.set_path(book.path)
        name_item = self.table.item(row, FILENAME_COL)
        if name_item is not None:
            name_item.setText(os.path.basename(book.path))
            name_item.setToolTip(book.path)
            self._apply_cover_icon(name_item, book)
        for i, (key, _label, multiline) in enumerate(FIELDS):
            col = FIRST_FIELD_COL + i
            item = self.table.item(row, col)
            if item is not None:
                item.setText(self._field_display_text(getattr(book.metadata, key, ""), multiline))
        self._update_status_cell(row, book)
        self._update_junk_cover_cell(row, book)
        self._set_row_dirty_style(row, book.dirty)

    # ------------------------------------------------------------------
    # Undo
    # ------------------------------------------------------------------

    @staticmethod
    def _snapshot_book(book: EpubBook) -> dict:
        return {
            "metadata": copy.deepcopy(book.metadata),
            "dirty": book.dirty,
            "cover_bytes": book.cover_bytes,
            "cover_mime": book.cover_mime,
            "cover_changed": book.cover_changed,
            "cover_removed": book.cover_removed,
            "image_replacements": dict(book._image_replacements),
            # Changes on every in-place save: tells a restore that the file
            # was saved after this snapshot was taken.
            "disk_stat": getattr(book, "_disk_stat", None),
        }

    @staticmethod
    def _restore_book(book: EpubBook, snapshot: dict) -> None:
        """Put back the metadata, cover and image replacements of `snapshot`.
        The unsaved flag is not taken from the snapshot: it is worked out
        against what the file holds now, since the book may have been saved,
        or had a repair staged, after the snapshot was taken."""
        saved_since = snapshot.get("disk_stat") != getattr(book, "_disk_stat", None)
        old_cover = book.cover_bytes
        old_changed, old_removed = book.cover_changed, book.cover_removed
        content_staged = getattr(book, "_content_staged", frozenset())
        current_images = book._image_replacements

        book.metadata = snapshot["metadata"]
        book.cover_bytes = snapshot["cover_bytes"]
        book.cover_mime = snapshot["cover_mime"]
        if not saved_since:
            book.cover_changed = snapshot["cover_changed"]
            book.cover_removed = snapshot["cover_removed"]
        elif snapshot["cover_bytes"] == old_cover:
            book.cover_changed, book.cover_removed = old_changed, old_removed
        else:
            # The file now holds another cover than the one put back: it must be written (or removed) again.
            book.cover_changed = snapshot["cover_bytes"] is not None
            book.cover_removed = snapshot["cover_bytes"] is None
        images = dict(snapshot["image_replacements"])
        for path in content_staged:  # removed running headers: a repair Undo does not take back
            if path in current_images:
                images[path] = current_images[path]
        book._image_replacements = images

        baseline = getattr(book, "baseline", None)
        if baseline is None:
            fields_differ = bool(snapshot["dirty"])
        else:
            fields_differ = history.fields_text(book.metadata) != baseline
        book.dirty = bool(
            fields_differ or book.cover_changed or book.cover_removed or book._image_replacements
            or getattr(book, "structure_staged", False)
        )

    def _push_undo(self, label: str, books: list[EpubBook]) -> None:
        """Call BEFORE mutating `books`."""
        if books:
            busy = _LazyBusy(self, "Saving undo information...")
            try:
                self.undo_manager.push(label, books, busy.wrap(self._snapshot_book))
            finally:
                busy.close()
            self.undo_act.setEnabled(True)
            self.redo_act.setEnabled(False)  # push() clears any pending redo

    def on_undo(self) -> None:
        # snapshot_fn passed too (not just restore_fn) so the state
        # being overwritten is captured onto the redo stack first --
        # see redactor_common.core.undo's own docstring.
        busy = _LazyBusy(self, "Undoing...")
        try:
            affected = self.undo_manager.undo(busy.wrap(self._restore_book), busy.wrap(self._snapshot_book))
        finally:
            busy.close()
        if not affected:
            return
        self._refresh_rows_full(affected)
        self._refresh_status()
        self._on_selection_changed()  # cover preview / bulk-edit fields may need refreshing
        self.undo_act.setEnabled(self.undo_manager.can_undo())
        self.redo_act.setEnabled(self.undo_manager.can_redo())

    def on_redo(self) -> None:
        busy = _LazyBusy(self, "Redoing...")
        try:
            affected = self.undo_manager.redo(busy.wrap(self._restore_book), busy.wrap(self._snapshot_book))
        finally:
            busy.close()
        if not affected:
            return
        self._refresh_rows_full(affected)
        self._refresh_status()
        self._on_selection_changed()
        self.undo_act.setEnabled(self.undo_manager.can_undo())
        self.redo_act.setEnabled(self.undo_manager.can_redo())

    # ------------------------------------------------------------------
    # Drag and drop
    # ------------------------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls()]
        recursive = app_settings.load_include_subfolders()

        found = run_busy(self, "Looking for EPUB files...", find_epubs, paths, recursive)
        if not found:
            self.status.showMessage("No EPUB files in what was dropped.", 6000)
            return
        self._load_paths(found)

    # ------------------------------------------------------------------
    # Loading files
    # ------------------------------------------------------------------

    def add_files_dialog(self) -> None:
        start_dir = app_settings.load_last_directory()
        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Open Files", start_dir, "EPUB files (*.epub)"
        )
        if paths:
            app_settings.save_last_directory(paths[0])
            self._load_paths(paths)

    def add_folder_dialog(self) -> None:
        # Qt's native folder picker can't multi-select directories at all
        # -- that's an OS limitation (Explorer's browse-folder dialog
        # only ever returns one), not something Qt chooses to omit. To
        # get real Ctrl/Shift-click multi-select, this uses Qt's own
        # (non-native) file dialog instead, with extended selection
        # turned on for its internal list/tree views -- the standard
        # workaround for this. Trade-off: the dialog looks like Qt's
        # file browser rather than the OS's native folder picker.
        start_dir = app_settings.load_last_directory()
        dialog = QFileDialog(
            self, "Open Folder (Ctrl/Shift-click to select more than one)", start_dir
        )
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        for view in dialog.findChildren(QListView) + dialog.findChildren(QTreeView):
            view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        if not dialog.exec():
            return
        folders = [f for f in dialog.selectedFiles() if os.path.isdir(f)]
        if not folders:
            return
        # Opening a folder replaces the current list rather than adding
        # to it -- choosing a whole new folder to work in usually means
        # starting fresh, not building up a mixed set from several
        # places (Open Files, or drag-and-drop, still add to whatever's
        # already loaded, since those are more often used specifically
        # to top up an existing working set with a few more files).
        # Same unsaved-changes confirmation as the existing Clear List
        # action, since this is functionally that action immediately
        # followed by loading the new folder(s).
        app_settings.save_last_directory(folders[-1])
        recursive = app_settings.load_include_subfolders()

        def scan() -> tuple[list[str], list[str]]:
            return find_epubs(folders, recursive), find_convertible_books(folders, recursive)

        # Look first, clear after: a folder with nothing to open must not wipe the current list.
        epub_paths, others = run_busy(self, "Looking for e-books...", scan)
        if conversion_safety.get_policy().on_open == conversion_safety.policy_mod.ON_OPEN_NEVER:
            others = []  # Preferences > Conversion: never offer to convert, so it is as if there were none
        if not epub_paths and not others:
            QMessageBox.information(
                self, "No EPUB Files",
                "No EPUB files found in that folder" + (" or its subfolders." if recursive else ".")
                + ("" if recursive else " (File > Include Subfolders is off.)"),
            )
            return
        if self.books and epub_paths:
            if self._has_unsaved_changes() and not self._confirm_discard(
                "clear the current list and open a new folder"
            ):
                return
            self.books = []
            self._rebuild_table()
            self._refresh_status()
        self._load_paths(epub_paths)
        self._offer_import_of_other_formats(others, epub_paths, folders)

    def _offer_import_of_other_formats(self, others: list[str], epub_paths: list[str],
                                       folders: list[str] | None = None) -> None:
        """Open Folder loads only .epub. Say what else Calibre could convert in those folders (and subfolders),
        and offer to open Import and Convert with the files already listed (redactor_common's convert offer;
        the box also has "Don't ask again for this folder", or "... for these folders" when several were opened:
        then the offer is skipped only when every one of them was declined before).

        What happens is the shared policy of Preferences > Conversion ("When a file needs converting"): ask (the
        box below, with its per-folder "Don't ask again", which applies to ask only), convert automatically (no
        question; a report lists what was done) or never (no offer)."""
        policy = conversion_safety.get_policy()
        if not others or policy.on_open == conversion_safety.policy_mod.ON_OPEN_NEVER:
            return
        if policy.on_open == conversion_safety.policy_mod.ON_OPEN_AUTO:
            self._convert_books_automatically(others, policy)
            return
        remember_key = None
        if folders:
            remember_key = folders[0] if len(folders) == 1 else list(folders)
        answer = offer_conversion(
            self, others, len(epub_paths), "EPUB", "EPUB",
            remember_key=remember_key, remember=_declined_convert_folders() if remember_key else None,
            noun="file", converter="Calibre", question="Open File > Import and Convert with them listed?",
            title="Other E-book Formats Found", yes_text="Yes", no_text="No",
        )
        if answer != CONVERT_YES:
            return
        dialog = EbookConvertDialog(self, initial_paths=others, policy=policy)
        if dialog.exec() == EbookConvertDialog.DialogCode.Accepted:
            converted = dialog.converted_epub_paths()
            if converted:
                self._load_paths(converted)

    def _convert_books_automatically(self, others: list[str], policy) -> None:
        """on_open = auto: the files are converted without asking (the same Calibre conversion as the Import and
        Convert dialog, each original then settled by the policy), loaded, and a report says what was done."""
        dialog = EbookConvertDialog(self, initial_paths=others, policy=policy)
        if not dialog._tool_path:
            QMessageBox.warning(
                self, "Convert Automatically",
                f"{len(others)} e-book(s) in other formats were found, but Calibre's ebook-convert could not be "
                "found, so nothing was converted. Set the Calibre folder in Tools > Preferences, or use "
                "File > Import and Convert.")
            return
        dialog.convert_all(dry_run=False, show_report=False, skip_existing=True)
        converted = dialog.converted_epub_paths()
        if converted:
            self._load_paths(converted)
        QMessageBox.information(self, "Converted Automatically", dialog.report_text or "Nothing was converted.")

    def _load_paths(self, paths: list[str]) -> None:
        # Normalize to the OS's native separator right at this single
        # choke point -- Qt's file dialogs and drag-and-drop both commonly
        # hand back forward-slash paths even on Windows (Qt's own internal
        # path convention), which os.path there tolerates as valid but
        # doesn't normalize, so the Path column would otherwise show a
        # mix of slash styles instead of native backslashes.
        paths = [os.path.normpath(p) for p in paths]
        # Compared case/abspath-normalized, like unique_path() does: on
        # Windows C:\Books\a.epub and c:\books\A.EPUB are one file.
        def _key(p: str) -> str:
            return os.path.normcase(os.path.abspath(p))

        already_loaded = {_key(b.path) for b in self.books}
        new_paths = []
        for p in paths:
            if _key(p) not in already_loaded:
                already_loaded.add(_key(p))  # the same file twice in one drop/selection
                new_paths.append(p)
        if not new_paths:
            if paths:  # say why nothing happened rather than doing nothing
                self.status.showMessage(f"Already in the list: {len(paths)} file(s), nothing new to load.", 6000)
            return

        added = 0
        failed = []
        dropped_paths: list[str] = []  # raised during load, so never added to the table

        def _step(path: str, _index: int) -> None:
            nonlocal added
            try:
                book = EpubBook(path)
            except Exception:  # noqa: BLE001 - a single unusually-broken file must never take down the whole batch
                # EpubBook._load() already catches every known kind of
                # corruption internally and sets load_error gracefully
                # instead of raising -- this is a second, broader safety
                # net for whatever kind that internal handling doesn't
                # yet anticipate, so one file can't crash loading for
                # every other file in the same batch.
                failed.append((path, traceback.format_exc(limit=2)))
                dropped_paths.append(path)
                return
            self.books.append(book)
            if book.load_error:
                failed.append((path, book.load_error))
            added += 1

        run_with_progress(
            self, new_paths, _step, "Loading books…",
            threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda path: f"Loading: {os.path.basename(path)}",
        )

        if added:
            self._rebuild_table()
        if failed:
            details = "\n".join(f"- {os.path.basename(p)}: {err}" for p, err in failed)
            in_table = len(failed) - len(dropped_paths)
            parts = []
            if in_table:
                parts.append(f"{in_table} file(s) could not be read as valid EPUBs and are "
                             f"shown highlighted in red. They will be skipped on save.")
            if dropped_paths:
                parts.append(f"{len(dropped_paths)} file(s) failed so badly they were not "
                             f"added to the list at all.")
            QMessageBox.warning(
                self,
                "Some files failed to load",
                " ".join(parts) + f"\n\n{details}",
            )
        self._refresh_status()

    # ------------------------------------------------------------------
    # Table population
    # ------------------------------------------------------------------

    def _select_books(self, books: list[EpubBook]) -> None:
        """Selects exactly the rows currently showing these books (any
        book no longer present -- e.g. removed -- is simply skipped).
        Used to restore a selection by book identity after an operation
        that repopulates the table wholesale, like _rebuild_table()."""
        rows_by_book = self._rows_by_book()
        first_row = None
        rows = set()
        for book in books:
            row = rows_by_book.get(book)
            if row is not None:
                rows.add(row)
                if first_row is None:
                    first_row = row
        model, selection = self.table.model(), self.table.selectionModel()
        # One selection made of runs of adjacent rows, set in ONE call: a
        # select() per book merged each into the selection so far (and ran
        # the selection-changed handler each time), about 13 s at 15,000 rows.
        combined = QItemSelection()
        ordered = sorted(rows)
        start = 0
        while start < len(ordered):
            end = start
            while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
                end += 1
            combined.select(model.index(ordered[start], 0), model.index(ordered[end], 0))
            start = end + 1
        selection.select(
            combined,
            QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
        )
        if first_row is not None:
            self.table.scrollTo(model.index(first_row, FILENAME_COL))

    def _rebuild_table(self) -> None:
        with perf_log.timed(f"_rebuild_table total ({len(self.books)} books)"):
            self._rebuilding_table = True
            try:
                self._rebuild_table_impl()
            finally:
                self._rebuilding_table = False
            # Once, with the final selection: a pending panel edit stays
            # pending if the same books are still selected, is applied if
            # the selection really changed, and is dropped only when its
            # books left the list (Remove, Refresh List, Clear).
            self._on_selection_changed()

    def _rebuild_table_impl(self) -> None:
        # Capture the current selection by BOOK IDENTITY (not row index)
        # before repopulating, and restore it after -- row indices alone
        # aren't reliable here, since sorting or a rename can shift which
        # book ends up at a given row. Without this, Qt's own selection
        # model has no way to know that when every row's items are being
        # replaced wholesale, and the selection ends up pointing at
        # whatever book now happens to occupy that row index -- looking
        # like the selection is "jumping" to a different book than the
        # one actually selected before.
        previously_selected = self._books_for_rows(self._selected_rows(), exclude_errors=False)

        self._updating_table = True
        with suspend_sorting(self.table):  # avoid reorder-mid-populate
            self.table.setRowCount(len(self.books))
            self._filename_item_by_book = {}  # repopulated fresh below, in _populate_row()
            self._junk_cover_item_by_book = {}  # ditto

            # Per-section timing across the whole populate loop below (see
            # core/perf_log.py) -- a no-op unless Settings -> Enable
            # Performance Logging is on. Stashed on self so _populate_row()
            # (called once per book via the lambda below) can record into
            # the SAME accumulator across the whole rebuild, rather than
            # each row producing its own separate summary.
            self._perf_accum = perf_log.Accumulator()

            # A plain, uninterrupted loop here blocks the whole UI thread
            # until every row is built -- fine for a handful of books, but
            # for a genuinely large library (thousands of rows) this can run
            # long enough to look exactly like a frozen, unresponsive app,
            # with no way to tell it's actually still working. No cancel
            # button, deliberately: unlike loading, this is just re-drawing
            # a decision that's already been made (files already loaded,
            # already saved, already deleted, ...), not an operation there's
            # any reason to interrupt partway through.
            run_with_progress(
                self, self.books, lambda book, row: self._populate_row(row, book), "Updating list…",
                threshold=REBUILD_PROGRESS_THRESHOLD, cancellable=False, update_every=50,
            )
            self._perf_accum.dump(f"_populate_row breakdown ({len(self.books)} books)")

            if not self._columns_sized and self.books:
                # Only ever auto-fits once, the very first time real content
                # lands in the table (and only when nothing was restored from
                # a previous session) -- otherwise this ran on every single
                # rebuild (after Save, Refresh, Undo, Delete, ...), silently
                # overwriting any manual column resizing every time.
                self.table.resizeColumnsToContents()
                self._columns_sized = True
        self._updating_table = False
        self._apply_filter(self.filter_edit.text())

        if previously_selected:
            self._select_books(previously_selected)

        # Load icons for whatever ended up visible after the above
        # (selection-restore can scroll the view) -- immediately, not
        # via the debounce timer, so the table doesn't sit with blank
        # icons for 150ms right after a rebuild finishes.
        self._request_icons_for_visible_rows()

    def _on_column_resized(self, _logical_index, _old_size, _new_size) -> None:
        if self._updating_table:
            # The one-time auto-fit (resizeColumnsToContents(), right
            # after populating the table) also fires this signal, once
            # per column -- not a real user resize, and importantly not
            # one that needs a row-height reflow either: auto-fit only
            # ever WIDENS columns to fit their content, which can't make
            # a cell wrap onto MORE lines than it already needed, only
            # fewer. Scheduling a full-table resizeRowsToContents() here
            # anyway was a real perf regression on a large library (every
            # auto-fit column triggers this once, debounced into exactly
            # one full-table re-measure pass either way, but on a huge
            # table even one pass is a real, previously non-existent cost
            # right after loading) -- skip it, matching the same guard
            # that already skips saving column widths here.
            return
        # Narrowing a column can change how much (if any) of a cell's text
        # wraps or gets clipped, which changes how tall its row needs to
        # be -- reflow row heights to match, debounced so a click-drag
        # resize doesn't re-measure the whole table on every pixel of
        # mouse movement. Restarted (not just started) on every event, so
        # it fires once when dragging actually stops.
        self._row_reflow_timer.start(120)
        widths = {COLUMN_KEYS[i]: self.table.columnWidth(i) for i in range(self.table.columnCount())}
        app_settings.save_column_widths_by_key(widths)

    def _reflow_table_rows(self) -> None:
        """Re-measures every row's height against its current content and
        column widths -- the fix for rows whose text wraps onto more (or
        fewer) lines than the row is currently tall enough to show
        cleanly, e.g. after a column was resized. Cheap to call whenever
        row heights might be stale; Qt only actually redraws what's
        visible.

        Measuring a row means laying out its cells' text, so over ROW_REFLOW_PROGRESS_THRESHOLD rows the one
        Qt call would freeze the window: it is done row by row under a progress dialog instead."""
        rows = self.table.rowCount()
        if rows < ROW_REFLOW_PROGRESS_THRESHOLD:
            self.table.resizeRowsToContents()
            return
        with ProgressReporter(self, rows, "Fitting row heights...", threshold=1, cancellable=False) as reporter:
            for row in range(rows):
                self.table.resizeRowToContents(row)
                if row % 100 == 99:
                    reporter.set_value(row + 1)

    def _apply_text_overflow_mode(self, mode: str) -> None:
        """Switches how an over-long cell value is shown when its column
        is too narrow -- "wrap" (grow the row), "ellipsis" (single-line,
        trailing "…"), or "clip" (single-line, hard cut, no "…"). See
        app_settings.load_text_overflow_mode() for the full rationale."""
        self._text_overflow_mode = mode
        # Outside Wrap Text a multi-line cell shows its text flattened to one
        # line; editing it there would save that flat copy and lose every
        # paragraph break, so those cells are edited in the side panel instead.
        self.table.locked_columns = frozenset() if mode == "wrap" else frozenset(
            FIRST_FIELD_COL + i for i, (_key, _label, multiline) in enumerate(FIELDS) if multiline
        )
        self.table.on_locked_edit = self._say_multiline_cell_is_locked
        self.table.setWordWrap(mode == "wrap")
        self.table.setTextElideMode(
            Qt.TextElideMode.ElideNone if mode == "clip" else Qt.TextElideMode.ElideRight
        )
        self._refresh_multiline_field_cells()
        self._reflow_table_rows()

    def _say_multiline_cell_is_locked(self) -> None:
        self.status.showMessage(
            "This cell shows the text on one line here. Edit it in the side panel, "
            "or turn on View > Text Wrapping > Wrap Text to edit it in the table.", 8000,
        )

    def set_text_overflow_mode(self, mode: str) -> None:
        """Settings -> Text Wrapping menu handler: applies `mode` and
        remembers it for next launch."""
        self._apply_text_overflow_mode(mode)
        app_settings.save_text_overflow_mode(mode)

    # ------------------------------------------------------------------
    # File > Export Settings... / Import Settings... (gui/settings_adapter.py)
    # ------------------------------------------------------------------

    def export_settings(self) -> None:
        export_settings(self, self._settings_adapter)

    def import_settings(self) -> None:
        import_settings(self, self._settings_adapter, on_applied=self._on_settings_imported)

    def _on_settings_imported(self, result) -> None:
        """Brings the live window in line with what an import just wrote.
        Recipe, patterns, field defaults, genre/language lists and the
        eReader services are read fresh by their dialogs, so they need
        nothing here."""
        applied = set(result.applied)
        if "columns" in applied:
            hidden = app_settings.load_hidden_column_keys(COLUMN_KEYS)
            widths = app_settings.load_column_widths_by_key(COLUMN_KEYS)
            for i, key in enumerate(COLUMN_KEYS):
                self.table.setColumnHidden(i, key in hidden and key != "filename")
                if key in widths:
                    self.table.setColumnWidth(i, widths[key])
            self._columns_sized = self._columns_sized or bool(widths)
            apply_column_order(
                self.table.horizontalHeader(),
                merge_column_order(app_settings.load_column_order(), COLUMN_KEYS),
                {key: i for i, key in enumerate(COLUMN_KEYS)},
            )
            self._on_columns_changed()
            self.tag_panel.reload_field_order()  # the imported side-panel field order
        if "view" in applied:
            mode = app_settings.load_text_overflow_mode()
            self._apply_text_overflow_mode(mode)
            get_action_registry(self)[f"text_wrap_mode_{mode}"].setChecked(True)
        if "covers" in applied:
            self._junk_cover_hashes = app_settings.load_junk_cover_hashes()
            self._refresh_all_junk_cover_cells()
            self._on_selection_changed()
        if "field_defaults" in applied:
            self._update_blank_language_default_action_state()
        if "history" in applied:
            # core/history reads the ini key on every save, so nothing to reload; just say what changed.
            state = "on" if history.history_enabled() else "off"
            self.status.showMessage(f"History is now {state} (from the imported settings).", 8000)

    def _redetect_tools(self) -> None:
        """Offered after an import: looks for Calibre and Sigil on THIS
        computer (PATH, then the usual install folders) and remembers what
        it finds, instead of trusting another machine's paths."""
        found = []
        calibre = find_calibre_install_dir(app_settings.load_calibre_install_dir())
        if calibre:
            app_settings.save_calibre_install_dir(calibre)
            found.append(f"Calibre: {calibre}")
        sigil = find_sigil(configured_path=app_settings.load_sigil_path())
        if sigil:
            app_settings.save_sigil_path(sigil)
            found.append(f"Sigil: {sigil}")
        QMessageBox.information(
            self, "Re-detect tools",
            ("Found:\n" + "\n".join(found)) if found
            else "Neither Calibre nor Sigil was found on this computer.",
        )

    def _refresh_multiline_field_cells(self) -> None:
        """Re-derives every multiline field's (currently just
        Description) displayed cell text for the CURRENT text-overflow
        mode -- whether embedded newlines are collapsed for display
        depends on the mode (see _field_display_text), unlike every
        other field's display text, which doesn't. Always re-read fresh
        from book.metadata rather than transformed from whatever's
        currently shown, so switching Wrap -> Truncate -> Wrap again
        round-trips cleanly instead of needing to "undo" a previous
        collapse. Cheap even for a large library: touches one column,
        not a full rebuild.

        Guarded by _updating_table, same reasoning as _refresh_row_full:
        without it, each item.setText() below fires _on_item_changed,
        which unconditionally writes item.text() back into
        book.metadata AND pushes an undo entry -- silently overwriting
        every book's real Description with the collapsed display text
        the moment the mode changed, not just changing what's shown.
        Real bug, caught by round-tripping Wrap -> Clip -> Wrap in
        test_main_window_table.py and finding the metadata itself had
        changed, not just the cell."""
        col = None
        for i, (key, _label, multiline) in enumerate(FIELDS):
            if key == "description":
                col = FIRST_FIELD_COL + i
                break
        if col is None:
            return
        was_updating = self._updating_table
        self._updating_table = True
        for row in range(self.table.rowCount()):
            book = self._book_for_row(row)
            if book is None:
                continue
            item = self.table.item(row, col)
            if item is not None:
                item.setText(self._field_display_text(book.metadata.description, multiline=True))
        self._updating_table = was_updating

    def _field_display_text(self, value: str, multiline: bool) -> str:
        """Table-cell text for a field value. For a multiline field
        (currently just Description), collapses embedded newlines (and
        any other whitespace runs) to single spaces UNLESS the current
        mode is "wrap" -- Wrap Text's whole point is showing the full
        value, and preserving real paragraph breaks there reads better
        (the same way a spreadsheet's own "wrap text" still respects an
        Alt+Enter line break inside a wrapped cell). In the two
        fixed-row-height modes (Truncate/Clip) collapsing is required,
        not just nicer: Qt renders a literal newline in cell text as a
        real line break regardless of the table's word-wrap setting
        (word wrap only controls whether ONE long line breaks to fit
        the column width, it doesn't suppress newlines already in the
        string) -- without this, a description containing raw HTML with
        embedded newlines between tags could blow a row's height up
        even in a "fixed row height" mode. Only affects what's shown in
        the table; the underlying metadata value (used for editing and
        saving) is untouched."""
        if multiline and self._text_overflow_mode != "wrap":
            return " ".join(value.split())
        return value

    def _populate_row(self, row: int, book: EpubBook) -> None:
        accum = self._perf_accum
        with accum.section("path+filename cells"):
            path_item = PathTableWidgetItem(book.path)  # the folder as text, the full path as tooltip and for Ctrl+C
            path_item.setFlags(path_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, PATH_COL, path_item)

            name_item = QTableWidgetItem(os.path.basename(book.path))
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            name_item.setToolTip(book.path)
            name_item.setData(Qt.ItemDataRole.UserRole, book)
            self._filename_item_by_book[book] = name_item
            self.table.setItem(row, FILENAME_COL, name_item)

        with accum.section("cover icon (_apply_cached_cover_icon_only)"):
            self._apply_cached_cover_icon_only(name_item, book)

        with accum.section("status cell"):
            status_item = QTableWidgetItem(book.status_text)
            status_item.setFlags(status_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, STATUS_COL, status_item)
            self._update_status_cell(row, book)

        if book.load_error:
            with accum.section("load-error row styling"):
                for col in range(self.table.columnCount()):
                    item = self.table.item(row, col) or QTableWidgetItem()
                    item.setBackground(ERROR_COLOR)
                    item.setForeground(HIGHLIGHT_TEXT_COLOR)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(row, col, item)
                name_item.setToolTip(f"{book.path}\nError: {book.load_error}")
            return

        with accum.section("field cells"):
            for i, (key, _label, multiline) in enumerate(FIELDS):
                col = FIRST_FIELD_COL + i
                value = self._field_display_text(getattr(book.metadata, key, ""), multiline)
                item = NumericTableWidgetItem(value) if key in NUMERIC_FIELD_KEYS else QTableWidgetItem(value)
                self.table.setItem(row, col, item)

        with accum.section("junk cover cell (_update_junk_cover_cell)"):
            junk_item = QTableWidgetItem("")
            junk_item.setFlags(junk_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, JUNK_COVER_COL, junk_item)
            self._junk_cover_item_by_book[book] = junk_item
            self._update_junk_cover_cell(row, book)

        with accum.section("cover size cell"):
            self._update_cover_size_cell(row, book)

        with accum.section("dirty row styling"):
            self._set_row_dirty_style(row, book.dirty)

    def _update_cover_size_cell(self, row: int, book: EpubBook) -> None:
        """The Cover column: the cover's size, yellow when low-res, red
        when missing (gui/cover_quality.py); sorts by height."""
        text, background, tooltip, sort_value = cover_quality.describe(book)
        item = NumericTableWidgetItem(text, sort_value=sort_value)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(tooltip)
        if background is not None:
            item.setBackground(background)
            item.setForeground(HIGHLIGHT_TEXT_COLOR)
        self.table.setItem(row, COVER_SIZE_COL, item)

    def _update_status_cell(self, row: int, book: EpubBook) -> None:
        item = self.table.item(row, STATUS_COL)
        if item is None:
            return
        if book.save_error:
            # Takes priority over the normal validation status -- failing
            # to persist your edits is the more urgent thing to know
            # about, and this flag is exactly what keeps that visible
            # between Save attempts (see _save_books()) rather than only
            # surfacing once, in a dialog, at the moment the save failed.
            item.setText("SAVE FAILED")
            item.setToolTip(f"Could not save this file: {book.save_error}\n\nDouble-click to retry.")
            item.setBackground(SAVE_FAILED_COLOR)
            item.setForeground(HIGHLIGHT_TEXT_COLOR)
            return
        # A stamped book shows "STATUS · date" (see EpubBook.status_text);
        # the colour always follows the live verdict.
        item.setText(book.status_text)
        item.setToolTip(book.status_tooltip())
        color = STATUS_CELL_COLORS.get(book.validation_status)
        if color is not None:
            item.setBackground(color)
            item.setForeground(HIGHLIGHT_TEXT_COLOR)
        else:
            item.setData(Qt.ItemDataRole.BackgroundRole, None)
            item.setData(Qt.ItemDataRole.ForegroundRole, None)

    def _book_is_junk_cover(self, book: EpubBook) -> bool:
        """A book's cover counts as "junk" purely by matching an
        already-flagged cover image byte-for-byte (see EpubBook.cover_hash)
        -- there's no per-book flag to drift out of sync, so flagging (or
        unflagging) one book's cover always correctly covers every other
        loaded book sharing that exact same cover image too."""
        cover_hash = book.cover_hash
        return cover_hash is not None and cover_hash in self._junk_cover_hashes

    def _update_junk_cover_cell(self, row: int, book: EpubBook) -> None:
        """Sets the Junk Cover cell from a cached hash if book's cover
        hasn't changed since it was last hashed, or a neutral (not
        flagged) state plus a background hash request otherwise -- see
        redactor_common.gui.async_hash_cache's module docstring. The
        real result for a genuine miss arrives later, via
        _on_cover_hash_ready(), updating this cell alone. Mirrors
        _apply_cover_icon()'s exact shape for the exact same reason:
        SHA-256-hashing every book's full cover image synchronously,
        once per book, on every table rebuild, is real, avoidable cost
        for a large library."""
        item = self.table.item(row, JUNK_COVER_COL)
        if item is None:
            return
        if not book.cover_bytes:
            self._apply_junk_cover_style(item, False)
            return
        with self._perf_accum.section("  junk cover: get_cached_hash"):
            cached = self._cover_hash_cache.get_cached_hash(book, book.cover_bytes)
        if cached is not None:
            book.set_cached_cover_hash(book.cover_bytes, cached)  # keep EpubBook's own sync cache warm too
            self._apply_junk_cover_style(item, cached in self._junk_cover_hashes)
            return
        self._apply_junk_cover_style(item, False)  # neutral until the background hash finishes
        with self._perf_accum.section("  junk cover: request (queue hash)"):
            self._cover_hash_cache.request(book, book.cover_bytes, book.cover_bytes)

    def _on_cover_hash_ready(self, book: EpubBook, digest: str) -> None:
        """A background cover hash (queued by _update_junk_cover_cell's
        cache-miss path) has finished. Sets ONLY this book's Junk Cover
        cell, applied directly to the item captured in
        _junk_cover_item_by_book at population time -- same reasoning
        as _on_cover_icon_ready() for not re-deriving the row."""
        if digest:
            book.set_cached_cover_hash(book.cover_bytes, digest)
        item = self._junk_cover_item_by_book.get(book)
        if item is not None:
            self._apply_junk_cover_style(item, bool(digest) and digest in self._junk_cover_hashes)

    @staticmethod
    def _apply_junk_cover_style(item: QTableWidgetItem, is_junk: bool) -> None:
        item.setText("Junk" if is_junk else "")
        if is_junk:
            item.setToolTip(
                "Flagged as a junk cover -- shares its cover image with every other book "
                "flagged this way. See Metadata > Cover > Regenerate Junk Covers…"
            )
            item.setBackground(JUNK_COVER_COLOR)
            item.setForeground(HIGHLIGHT_TEXT_COLOR)
        else:
            item.setToolTip("")
            item.setData(Qt.ItemDataRole.BackgroundRole, None)
            item.setData(Qt.ItemDataRole.ForegroundRole, None)

    def _on_cell_double_clicked(self, row: int, col: int) -> None:
        if col == FILENAME_COL:
            book = self._book_for_row(row)
            if book is not None and not book.load_error:
                self.rename_single_file(book)
            elif book is not None:
                self.status.showMessage("This file could not be read as an EPUB, so it can't be renamed here.", 6000)
            return
        if col != STATUS_COL:
            return
        book = self._book_for_row(row)
        if book is None:
            return
        if book.save_error:
            reply = QMessageBox.question(
                self, "Retry Save?",
                f"This book failed to save:\n\n{book.save_error}\n\n"
                "Retry saving it now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.retry_save(book)
            return
        self._show_validation_dialog([book])

    def rename_single_file(self, book: EpubBook) -> None:
        """Quick, direct rename of a single book's file on disk -- for
        fixing a typo or small mistake in the filename without going
        through the pattern-based Rename/Export tool. Acts on disk
        immediately (not staged until Save), same as Rename/Export's own
        "rename in place" mode -- and, like that, isn't tracked by Undo,
        which only ever covers in-memory metadata edits, never file
        operations. Triggered by double-clicking a Filename cell, or via
        the table's right-click menu."""
        # Prompt/validate/rename/error-report is redactor_common's
        # rename_single_file(), extracted from this method (2026-09-23
        # this app switched to the shared copy too).
        if prompt_rename_single_file(self, book.path, lambda new_path: setattr(book, "path", new_path),
                                     log=_rename_log()):
            self._refresh_row_full(book)
            self._refresh_status()

    def undo_last_rename(self) -> None:
        """File > Undo Last Rename...: renames the newest logged rename back
        (redactor_common's rename log -- renames aren't on the Undo stack,
        which covers metadata edits only)."""
        def restored(new_path: str, old_path: str) -> None:
            wanted = os.path.normcase(os.path.abspath(new_path))
            for item in self.books:
                if os.path.normcase(os.path.abspath(str(item.path))) == wanted:
                    item.path = str(old_path)

        if undo_last_rename(self, _rename_log(), restored):
            self._rebuild_table()
            self._refresh_status()

    def rename_selected_file(self) -> None:
        """F2 entry point (Explorer convention: select one item, press
        F2, rename it directly) -- same guard the right-click "Rename
        File…" item uses (exactly one book selected, no load error,
        via _currently_selected_books()), since F2 and that menu item
        are the same action reached two ways."""
        selected = self._currently_selected_books()
        if len(selected) == 1:
            self.rename_single_file(selected[0])
        elif not selected:
            self.status.showMessage("Rename File: select one book first.", 6000)
        else:
            self.status.showMessage(
                f"Rename File renames one book at a time ({len(selected)} are selected). "
                "For several, use File > Rename / Export / Move.", 8000,
            )

    def _apply_cached_cover_icon_only(self, item: QTableWidgetItem, book: EpubBook) -> None:
        """Sets item's icon from cache if already decoded, or a blank
        placeholder otherwise -- but, unlike _apply_cover_icon() below,
        never itself queues a decode for a cache miss. Used by
        _populate_row(), so a table rebuild never eagerly decodes
        (or even just queues a decode for) every book's cover -- for a
        large library, only a small fraction of rows are ever actually
        scrolled to, so that was real, mostly-wasted work. See
        _request_icons_for_visible_rows(), which calls the real
        _apply_cover_icon() below, only for whatever's currently
        visible."""
        if not book.cover_bytes:
            item.setIcon(QIcon())
            return
        with self._perf_accum.section("  cover icon: get_cached_icon"):
            cached = self._cover_icon_cache.get_cached_icon(book, book.cover_bytes)
        item.setIcon(cached if cached is not None else QIcon())

    def _apply_cover_icon(self, item: QTableWidgetItem, book: EpubBook) -> None:
        """Sets item's icon from book.cover_bytes -- from cache if
        book's cover hasn't changed since it was last computed
        (checked by identity, not content: cover_bytes is reassigned,
        never mutated in place, whenever a cover actually changes, so
        `is` is enough and never re-hashes potentially large image
        bytes on every rebuild), or a blank placeholder immediately
        plus a background decode request otherwise -- see
        redactor_common.gui.async_icon_cache's module docstring. The
        real icon for a genuine miss arrives later, via
        _on_cover_icon_ready(), updating this cell alone. Only called
        for rows _request_icons_for_visible_rows() has determined are
        actually visible -- see _apply_cached_cover_icon_only() above
        for the (never-decode-queueing) version _populate_row() uses
        for every row regardless of visibility."""
        if not book.cover_bytes:
            item.setIcon(QIcon())
            return
        with self._perf_accum.section("  cover icon: get_cached_icon"):
            cached = self._cover_icon_cache.get_cached_icon(book, book.cover_bytes)
        if cached is not None:
            item.setIcon(cached)
            return
        item.setIcon(QIcon())
        with self._perf_accum.section("  cover icon: request (queue decode)"):
            self._cover_icon_cache.request(book, book.cover_bytes, book.cover_bytes)

    def _schedule_icon_visibility_check(self, *_args) -> None:
        """Re-check which rows are visible once things settle (e.g. after
        a filter change) -- see VisibleRowsWatcher."""
        self._visible_rows.schedule()

    def _request_icons_for_visible_rows(self) -> None:
        """Request icons for the currently visible rows right now."""
        self._visible_rows.check_now()

    def _load_icons_for_rows(self, rows: list[int]) -> None:
        """VisibleRowsWatcher callback: queue a real icon decode (see
        _apply_cover_icon) only for these on-screen rows (plus buffer).
        A huge library's "Updating list" cost used to include decoding
        every book's cover up front, when a user can only ever look at a
        couple dozen rows at once. Safe to call repeatedly: a cached icon
        is just re-applied, and a decode already in flight isn't queued
        twice (AsyncIconCache tracks that now)."""
        for row in rows:
            book = self._book_for_row(row)
            if book is None or book.load_error:
                continue
            item = self.table.item(row, FILENAME_COL)
            if item is not None:
                self._apply_cover_icon(item, book)

    def _on_cover_icon_ready(self, book: EpubBook, icon: QIcon) -> None:
        """A background cover decode (queued by _apply_cover_icon's
        cache-miss path) has finished. Sets ONLY this book's icon, never
        a rebuild, never any other cell. Applied directly to the item
        object captured in _filename_item_by_book at population time,
        not re-looked-up by row -- Qt's own column-sort reorders items
        between rows without any callback into this project's code, but
        the ITEM object itself is the same object throughout a sort (Qt
        moves item pointers between row slots, it doesn't recreate
        them), so setIcon() on the captured reference always lands on
        whichever row this book currently occupies, correctly, without
        needing to re-derive that row at all."""
        item = self._filename_item_by_book.get(book)
        if item is not None:
            item.setIcon(icon)

    def _set_row_dirty_style(self, row: int, dirty: bool) -> None:
        for col in range(self.table.columnCount()):
            if col == STATUS_COL:
                continue  # keeps its own OK/ISSUES/INVALID color, set by _update_status_cell
            item = self.table.item(row, col)
            if item is None:
                continue
            if dirty:
                item.setBackground(DIRTY_COLOR)
                item.setForeground(HIGHLIGHT_TEXT_COLOR)
            else:
                # Clear any override entirely (pass None, not an empty
                # QBrush -- QBrush()'s default color is black, which
                # would silently force black text regardless of theme).
                # With no override at all, the item falls back to
                # whatever the current theme's normal colors are.
                item.setData(Qt.ItemDataRole.BackgroundRole, None)
                item.setData(Qt.ItemDataRole.ForegroundRole, None)

    # ------------------------------------------------------------------
    # Editing
    # ------------------------------------------------------------------

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        row = item.row()
        col = item.column()
        if col in (PATH_COL, FILENAME_COL, STATUS_COL, JUNK_COVER_COL, COVER_SIZE_COL):
            return
        book = self._book_for_row(row)
        if book is None or book.load_error:
            return
        key, label, _multiline = FIELDS[col - FIRST_FIELD_COL]
        self._push_undo(f"Edit {label}", [book])
        book.apply_metadata({key: item.text()})
        self._set_row_dirty_style(row, book.dirty)
        self._refresh_status()

    def _on_selection_changed(self) -> None:
        if self._rebuilding_table:
            # Mid-rebuild the selection flickers (rows replaced, cleared,
            # restored); _rebuild_table_impl() calls this once at the end.
            return
        books = self._currently_selected_books()
        same_selection = {id(b) for b in books} == {id(b) for b in self.tag_panel.current_books()}
        if not same_selection:
            self._commit_pending_panel_edits()
        # A refresh of the same selection (after Undo, a rebuild, an
        # operation on these books) keeps the pending edit pending.
        self.tag_panel.set_selection(books, keep_pending=same_selection)
        # Reflects/acts on the FIRST selected book, same "first of N"
        # convention the cover preview itself uses for a mixed selection.
        self.tag_panel.set_cover_junk_flagged(bool(books) and self._book_is_junk_cover(books[0]))

    def _commit_pending_panel_edits(self) -> int:
        """Applies what is ticked/typed in the bulk-edit panel but not yet
        Applied to the books the panel was showing (the PREVIOUS selection,
        when called on a selection change), through the normal Apply path:
        one undo entry, rows marked changed. Otherwise a selection change
        silently threw the typing away. Books since removed from the list
        are skipped, as are fields already holding the typed value; nothing
        left -> no undo entry, no message. Returns the number of books."""
        live = {id(b) for b in self.books}
        books = [b for b in self.tag_panel.current_books() if id(b) in live and not b.load_error]
        pending = self.tag_panel.pending_edits()
        values = {
            key: value for key, value in pending.items()
            if any((getattr(b.metadata, key, "") or "") != value for b in books)
        }
        if not books or not values:
            return 0
        self._apply_bulk_edit(values, books)
        self.status.showMessage(f"Applied pending edits to {len(books)} book{'' if len(books) == 1 else 's'}", 8000)
        return len(books)

    def _apply_bulk_edit(self, values: dict, books: list[EpubBook] | None = None) -> None:
        """books: None = the current selection (the Apply action)."""
        if books is None:
            books = self._currently_selected_books()
        if not books:
            # Can normally only happen now via save_changed()/save_as_copies()
            # calling tag_panel.apply_bulk_edit() proactively -- the toolbar
            # Apply action itself is disabled whenever nothing's selected,
            # so this guards against a spurious no-op undo entry in that case.
            return
        self._push_undo("Bulk edit", books)
        self._updating_table = True
        with suspend_sorting(self.table):  # keep row positions stable mid-loop
            rows_by_book = self._rows_by_book()

            def _apply(book: EpubBook, _i: int) -> None:
                book.apply_metadata(values)
                row = rows_by_book.get(book)
                if row is None:
                    return
                for i, (key, _label, multiline) in enumerate(FIELDS):
                    if key in values:
                        col = FIRST_FIELD_COL + i
                        item = self.table.item(row, col)
                        if item is not None:
                            item.setText(self._field_display_text(getattr(book.metadata, key, ""), multiline))
                self._set_row_dirty_style(row, book.dirty)

            # Not cancellable: one Undo entry covers the whole apply, so a
            # half-applied edit would be a confusing state to leave behind.
            run_with_progress(
                self, books, _apply, "Applying changes…",
                threshold=REBUILD_PROGRESS_THRESHOLD, cancellable=False, update_every=50,
            )
        self._updating_table = False
        self._refresh_status()

    # ------------------------------------------------------------------
    # Search & Replace
    # ------------------------------------------------------------------

    def open_search_replace_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to search)."
            )
            return

        def get_value(book: EpubBook, field_key: str) -> str:
            # Filename includes the extension here, as this app's Search &
            # Replace always has -- _apply_filename_search_replace() splits
            # it back off.
            if field_key == FILENAME_FIELD_KEY:
                return os.path.basename(book.path)
            return getattr(book.metadata, field_key, "") or ""

        dialog = SearchReplaceDialog(
            target_books, [(key, label) for key, label, _multiline in FIELDS], get_value,
            lambda book: os.path.basename(book.path), include_filename=True,
            is_excluded=lambda book: bool(book.load_error), item_noun="book", parent=self,
        )
        if dialog.exec() != SearchReplaceDialog.DialogCode.Accepted:
            return

        field_key = dialog.result_field_key()
        changes = dialog.accepted_changes()  # index in target_books -> new value
        if not changes:
            return

        if field_key == FILENAME_FIELD_KEY:
            self._apply_filename_search_replace(target_books, changes)
        else:
            affected_books = [target_books[i] for i in changes]
            self._push_undo("Search & Replace", affected_books)
            for i, new_value in changes.items():
                target_books[i].apply_metadata({field_key: new_value})
            self._refresh_rows_full(affected_books)
            self._refresh_status()
            self._on_selection_changed()  # bulk-edit panel may be showing a field this just changed

    def _apply_filename_search_replace(self, books: list[EpubBook], changes: dict[int, str]) -> None:
        """Filename changes are physical renames, same mechanics as
        Rename/Export -- and, like that feature, deliberately NOT covered
        by Undo (see core/undo.py)."""
        taken: set[str] = set()
        errors: list[tuple[str, str]] = []
        succeeded = 0
        renamed: list[tuple[str, str]] = []

        def _rename(item: tuple[int, str], _n: int) -> None:
            nonlocal succeeded
            i, new_filename = item
            book = books[i]
            try:
                # The extension stays as it is (only its case may change): a
                # book renamed to ".zip" would vanish from Open Folder.
                old_ext = os.path.splitext(book.path)[1] or ".epub"
                if not new_filename.lower().endswith(old_ext.lower()) or len(new_filename) == len(old_ext):
                    errors.append((book.path, f"not renamed: the extension ({old_ext}) cannot be changed or removed here"))
                    return
                stem, ext = new_filename[: -len(old_ext)], new_filename[-len(old_ext):]
                problem = validate_filename_stem(stem)
                if problem:
                    errors.append((book.path, problem))
                    return
                directory = os.path.dirname(book.path)
                # own_path: the book's own file is no clash, so a case-only change ("my book" -> "My Book")
                # is not numbered "(2)".
                new_path = unique_path(directory, stem, ext, taken, own_path=book.path)
                old_path = book.path
                os.rename(book.path, new_path)
                book.path = new_path
                renamed.append((old_path, new_path))
                taken.add(os.path.normcase(os.path.abspath(new_path)))
                succeeded += 1
            except OSError as exc:
                errors.append((book.path, str(exc)))

        run_with_progress(
            self, list(changes.items()), _rename, "Renaming files…", threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda item: f"Renaming: {os.path.basename(books[item[0]].path)}",
        )
        _rename_log().record("Search/Replace (filename)", renamed)

        self._rebuild_table()
        self._refresh_status()
        total = len(changes)
        if not errors:
            QMessageBox.information(self, "Done", f"Renamed {succeeded} of {total} file(s).")
        else:
            details = summarize_errors([f"{os.path.basename(p)}: {err}" for p, err in errors])
            QMessageBox.warning(
                self, "Some files failed",
                f"{succeeded} of {total} succeeded.\n\nFailed: {details}",
            )

    # ------------------------------------------------------------------
    # Cover image
    # ------------------------------------------------------------------

    def on_cover_add_replace(self) -> None:
        books = self._currently_selected_books()
        if not books:
            QMessageBox.information(
                self, "No books selected", "Select at least one book first."
            )
            return
        start_dir = app_settings.load_last_directory()
        path, _filter = QFileDialog.getOpenFileName(self, "Choose Cover Image", start_dir, IMAGE_FILE_FILTER)
        if not path:
            return
        app_settings.save_last_directory(path)
        try:
            with open(path, "rb") as f:
                image_bytes = f.read()
        except OSError as exc:
            QMessageBox.warning(self, "Couldn't read image", str(exc))
            return
        mime = mimetypes.guess_type(path)[0] or "image/jpeg"

        self._push_undo("Change cover", books)
        skipped = [b for b in books if not b.set_cover(image_bytes, mime)]
        self._refresh_affected_rows(books)
        self._warn_drm_covers_skipped(skipped)

    def on_cover_generate(self) -> None:
        """The panel's own "Generate" button -- applies directly to the
        current table selection, same immediacy as Add/Replace and
        Delete right next to it (you're already looking at the live
        cover preview, so there's nothing a separate preview step would
        add here). For generating across many books at once with a
        review table first, see Metadata > Cover > Generate Cover from
        Metadata instead (gui/cover_generator_dialog.py)."""
        books = self._currently_selected_books()
        if not books:
            QMessageBox.information(
                self, "No books selected", "Select at least one book first."
            )
            return
        self._push_undo("Generate cover from metadata", books)
        drm_skipped: list[EpubBook] = []

        def _generate(book: EpubBook, _i: int) -> None:
            m = book.metadata
            image_bytes = generate_cover_image(m.title, m.authors_str, m.series, m.series_index)
            if not book.set_cover(image_bytes, "image/png"):
                drm_skipped.append(book)

        # Cancellable: books already done keep their new cover (and the
        # one Undo entry covers them all, unchanged ones included).
        run_with_progress(
            self, books, _generate, "Generating covers…", threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda book: f"Generating: {os.path.basename(book.path)}",
        )
        self._refresh_affected_rows(books)
        self._warn_drm_covers_skipped(drm_skipped)

    def _warn_drm_covers_skipped(self, books: list[EpubBook]) -> None:
        """Books whose cover file is DRM-encrypted are left alone by
        EpubBook.set_cover(); tell the user which ones."""
        if not books:
            return
        names = "\n".join(f"- {os.path.basename(b.path)}" for b in books[:10])
        more = f"\n...and {len(books) - 10} more" if len(books) > 10 else ""
        QMessageBox.warning(
            self, "Cover not changed",
            f"{len(books)} book(s) have a DRM-encrypted cover image, which can't be replaced "
            f"without corrupting it, so they were left as they are:\n\n{names}{more}",
        )

    def on_cover_delete(self) -> None:
        books = self._currently_selected_books()
        if not books:
            QMessageBox.information(
                self, "No books selected", "Select at least one book first."
            )
            return
        self._push_undo("Delete cover", books)
        for book in books:
            book.remove_cover()
        self._refresh_affected_rows(books)

    def on_cover_toggle_junk(self) -> None:
        """The cover preview panel's Junk button -- which direction to go
        is decided from the FIRST selected book's current flagged state
        (same "first of N" convention the preview itself uses), then
        applied via the same flag/unflag methods the table right-click
        uses, which already act on the whole current selection."""
        books = self._currently_selected_books()
        if not books:
            QMessageBox.information(
                self, "No books selected", "Select at least one book first."
            )
            return
        if self._book_is_junk_cover(books[0]):
            self.unflag_selected_covers_as_junk()
        else:
            self.flag_selected_covers_as_junk()

    def _refresh_affected_rows(self, books: list[EpubBook]) -> None:
        # Guards the Junk Cover cell's item.setText() below the same way
        # _refresh_row_full() does -- without it, _on_item_changed would
        # treat it as a user edit and push a bogus undo entry.
        was_updating = self._updating_table
        self._updating_table = True
        with suspend_sorting(self.table):
            rows_by_book = self._rows_by_book()

            def _refresh(book: EpubBook, _i: int) -> None:
                row = rows_by_book.get(book)
                if row is None:
                    return
                item = self.table.item(row, FILENAME_COL)
                if item is not None:
                    self._apply_cover_icon(item, book)
                self._set_row_dirty_style(row, book.dirty)
                self._update_junk_cover_cell(row, book)  # cover just changed -- its hash may have too
                self._update_cover_size_cell(row, book)

            # Re-hashes each changed cover: thousands of them take a while.
            run_with_progress(
                self, books, _refresh, "Updating covers…",
                threshold=REBUILD_PROGRESS_THRESHOLD, cancellable=False, update_every=50,
            )
        self._updating_table = was_updating
        self._refresh_status()
        self._on_selection_changed()  # refresh the cover preview panel too

    # ------------------------------------------------------------------
    # Junk Cover flag (table right-click) / Regenerate Junk Covers (Metadata > Cover)
    # ------------------------------------------------------------------

    def flag_selected_covers_as_junk(self) -> None:
        """Flags every SELECTED book's cover image as junk -- and, because
        the flag lives on the cover's hash rather than any one book, that
        immediately flags every OTHER loaded book sharing that exact same
        cover image too, whether or not it's currently selected. Not
        pushed to Undo: this isn't an edit to a book's own content, just
        a standing note about a cover image (persisted the same way as a
        column width or a custom genre, see app_settings.py), so it
        doesn't dirty the book or need saving."""
        books = self._currently_selected_books()
        new_hashes = self._selected_cover_hashes(books, "Reading covers...")
        if not new_hashes:
            QMessageBox.information(
                self, "No cover to flag", "None of the selected book(s) have a cover to flag."
            )
            return
        self._junk_cover_hashes |= new_hashes
        app_settings.save_junk_cover_hashes(self._junk_cover_hashes)
        self._refresh_all_junk_cover_cells()
        self._on_selection_changed()  # cover preview panel's Junk button may need to flip to "Unflag"

    def _selected_cover_hashes(self, books: list[EpubBook], label: str) -> set:
        """The cover fingerprints of `books` (None skipped). A book's `cover_hash` unzips and decodes its cover the
        first time it is asked for, so a big selection runs under a progress dialog (not cancellable: the
        flag/unflag that follows needs the full set)."""
        hashes: set = set()

        def _hash(book: EpubBook, _i: int) -> None:
            value = book.cover_hash
            if value is not None:
                hashes.add(value)

        run_with_progress(self, books, _hash, label, threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False)
        return hashes

    def unflag_selected_covers_as_junk(self) -> None:
        """The exact inverse of flag_selected_covers_as_junk() above --
        same reasoning applies in reverse: unflagging any one book whose
        cover is currently flagged un-flags every other book sharing that
        exact cover image too."""
        books = self._currently_selected_books()
        hashes_to_clear = self._selected_cover_hashes(books, "Reading covers...")
        if not hashes_to_clear:
            self.status.showMessage("Unflag Cover as Junk: none of the selected books has a cover.", 6000)
            return
        self._junk_cover_hashes -= hashes_to_clear
        app_settings.save_junk_cover_hashes(self._junk_cover_hashes)
        self._refresh_all_junk_cover_cells()
        self._on_selection_changed()  # cover preview panel's Junk button may need to flip to "Flag"

    def _refresh_all_junk_cover_cells(self) -> None:
        """Re-checks every loaded book's Junk Cover cell against the
        current flagged-hash set. Unlike _refresh_affected_rows(), this
        has to cover every loaded book, not just the ones just acted on --
        flagging (or unflagging) one book's cover can affect every OTHER
        book that happens to share the exact same cover image."""
        was_updating = self._updating_table
        self._updating_table = True
        with suspend_sorting(self.table):
            rows_by_book = self._rows_by_book()

            def _update(book: EpubBook, _i: int) -> None:
                row = rows_by_book.get(book)
                if row is not None:
                    self._update_junk_cover_cell(row, book)

            run_with_progress(
                self, self.books, _update, "Updating list…",
                threshold=REBUILD_PROGRESS_THRESHOLD, cancellable=False, update_every=50,
            )
        self._updating_table = was_updating

    def open_find_better_covers_dialog(self) -> None:
        """Metadata > Cover > Find Better Covers…: for the selected books (or all)
        that have an ISBN, asks Open Library for its cover and offers the
        ones LARGER than the current cover (or where there is none) side
        by side -- see core/better_cover.py, gui/better_cover_dialog.py.
        Applied as one Undo step, written on Save."""
        from core.better_cover import IsbnCoverError, IsbnCoverLimitError, fetch_cover_for_isbn
        from gui.better_cover_dialog import BetterCoverDialog
        from redactor_common.gui.background_call import call_in_background

        rows = self._selected_rows()
        books = self._books_for_rows(rows) if rows else self._visible_books()
        with_isbn = [b for b in books if (b.metadata.isbn or "").strip()]
        if not with_isbn:
            QMessageBox.information(
                self, "Find Better Covers",
                "None of these books has an ISBN -- the cover is looked up by ISBN. "
                "Look one up first (Metadata > Look Up > Google Books / Open Library).",
            )
            return
        found: list = []
        problems: list[str] = []
        stopped = [""]
        # With a local Open Library database, an edition's own cover id is fetched directly
        # (no per-IP ISBN limit); without a hit it is the by-ISBN lookup as before.
        local_db = app_settings.load_open_library_database()
        local_db = local_db if local_db and os.path.isfile(local_db) else ""

        def _look_up(book: EpubBook, _index: int) -> None:
            if stopped[0]:
                return
            try:
                data = call_in_background(fetch_cover_for_isbn, book.metadata.isbn, local_db)
            except IsbnCoverLimitError as exc:
                stopped[0] = str(exc)
                return
            except IsbnCoverError as exc:
                problems.append(f"{os.path.basename(book.path)}: {exc}")
                return
            new_size = cover_quality.image_size(data)
            if new_size is None:
                return
            current = cover_quality.cover_size(book)
            if current is None or new_size[1] > current[1]:
                found.append((book, data))

        run_with_progress(
            self, with_isbn, _look_up, "Looking up covers by ISBN…", threshold=1,
            label_for=lambda b: f"Looking up: {os.path.basename(b.path)}",
        )
        notes = []
        if stopped[0]:
            notes.append(stopped[0])
        if problems:
            notes.append(f"{len(problems)} lookup(s) failed: " + "; ".join(problems[:3]))
        skipped = len(books) - len(with_isbn)
        if skipped:
            notes.append(f"{skipped} book(s) without an ISBN were skipped.")
        if not found:
            QMessageBox.information(
                self, "Find Better Covers",
                f"Open Library has no larger cover for {len(with_isbn)} book(s) with an ISBN."
                + ("\n\n" + "\n".join(notes) if notes else ""),
            )
            return
        dialog = BetterCoverDialog(found, "<br>".join(notes), self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        chosen = dialog.ticked()
        if not chosen:
            return
        self._push_undo("Find Better Covers", [book for book, _data in chosen])
        for book, data in chosen:
            book.set_cover(data, "image/jpeg")
        self._refresh_affected_rows([book for book, _data in chosen])

    def open_regenerate_junk_covers_dialog(self) -> None:
        """Metadata > Cover menu batch version of the table right-click's Flag
        Cover as Junk -- runs the exact same Generate Cover from Metadata
        preview/apply flow as Metadata > Cover > Generate Cover from Metadata
        (gui/cover_generator_dialog.py), just pre-filtered to books
        currently flagged, rather than the current selection."""
        target_books: list[EpubBook] = []

        def _step(book: EpubBook, _index: int) -> None:
            if not book.load_error and self._book_is_junk_cover(book):
                target_books.append(book)

        run_with_progress(
            self, self.books, _step, "Checking flagged covers…",
            cancellable=False, update_every=25,
        )
        if not target_books:
            QMessageBox.information(
                self, "No junk covers flagged",
                "No loaded books are currently flagged as junk covers. Right-click a book "
                "with a junk cover and choose \"Flag Cover as Junk\" first.",
            )
            return

        dialog = CoverGeneratorDialog(target_books, self)
        if dialog.exec() != CoverGeneratorDialog.DialogCode.Accepted:
            return

        covers = dialog.accepted_covers()  # book index -> (image_bytes, mime)
        if not covers:
            return

        affected_books = [dialog.books[i] for i in covers]
        self._push_undo("Regenerate junk covers", affected_books)
        for i, (image_bytes, mime) in covers.items():
            dialog.books[i].set_cover(image_bytes, mime)
        self._refresh_affected_rows(affected_books)

    # ------------------------------------------------------------------
    # Remove / clear / delete / refresh
    # ------------------------------------------------------------------

    def remove_selected(self) -> None:
        to_remove = self._books_for_rows(self._selected_rows(), exclude_errors=False)
        if not to_remove:
            self.status.showMessage("Remove from List: select the books to remove first.", 6000)
            return
        # Unsaved edits live only in memory: removing the row loses them (the sister apps ask too).
        # Text typed in the panel but not applied counts too; it is not applied here, so Undo gets no entry for it.
        remove_ids = {id(b) for b in to_remove}  # O(N), not O(N*M)
        pending = self.tag_panel.pending_edits()
        typed = any(
            (getattr(b.metadata, key, "") or "") != value
            for b in self.tag_panel.current_books() if id(b) in remove_ids and not b.load_error
            for key, value in pending.items()
        )
        if (typed or any(b.dirty for b in to_remove)) and not self._confirm_discard("remove these books from the list"):
            return
        self.books = [b for b in self.books if id(b) not in remove_ids]
        self._rebuild_table()
        self._refresh_status()

    def clear_list(self) -> None:
        if not self.books:
            self.status.showMessage("The list is already empty.", 6000)
            return
        if self._has_unsaved_changes() and not self._confirm_discard("clear the list"):
            return
        self.books = []
        self._rebuild_table()
        self._refresh_status()

    def on_delete_key(self) -> None:
        """The Delete key: asks whether the selected books are to be removed
        from the list (the files stay) or sent to the Recycle Bin. Remove from
        List is the default button, so Delete then Enter never deletes a file.
        The menu items act at once; this question is only for the key."""
        selected = self._books_for_rows(self._selected_rows(), exclude_errors=False)
        if not selected:
            self.status.showMessage("Delete: select the books first.", 6000)
            return
        choice = ask_remove_or_delete(
            self, len(selected), names=[os.path.basename(b.path) for b in selected], noun="book",
        )
        if choice == REMOVE:
            self.remove_selected()
        elif choice == DELETE:
            self.delete_files(confirm=False)  # the question above already asked

    def delete_files(self, confirm: bool = True) -> None:
        """Sends the selected books' files to the Recycle Bin (recoverable,
        not a permanent delete) and removes them from the list. Requires
        the send2trash package (in requirements.txt). `confirm=False` skips
        the Yes/No question (the Delete key's own question already asked)."""
        to_delete = self._books_for_rows(self._selected_rows(), exclude_errors=False)
        if not to_delete:
            QMessageBox.information(self, "No books selected", "Select at least one book to delete.")
            return
        if importlib.util.find_spec("send2trash") is None:
            QMessageBox.warning(
                self, "Can't delete files",
                "The send2trash package isn't installed. Run:\n\n"
                "    pip install -r requirements.txt\n\n"
                "and restart the app.",
            )
            return

        if confirm:
            preview = "\n".join(f"- {os.path.basename(b.path)}" for b in to_delete[:10])
            if len(to_delete) > 10:
                preview += f"\n...and {len(to_delete) - 10} more"
            reply = QMessageBox.question(
                self,
                "Delete Files (Recycle Bin)?",
                f"Send {len(to_delete)} file(s) to the Recycle Bin?\n\n{preview}\n\n"
                "This removes them from disk (recoverable from the Recycle Bin) "
                "and from this list.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        deleted: list[EpubBook] = []
        errors: list[tuple[str, str]] = []

        def _trash(book: EpubBook, _i: int) -> None:
            try:
                move_to_trash(book.path)  # redactor_common's shared Recycle Bin helper
                deleted.append(book)
            except TrashError as exc:
                errors.append((book.path, str(exc)))

        # Cancellable: each file is trashed independently, so stopping
        # partway leaves the rest untouched and in the list.
        run_with_progress(
            self, to_delete, _trash, "Deleting files…", threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda book: f"Deleting: {os.path.basename(book.path)}",
        )

        self._drop_trashed_books(deleted)

        if errors:
            details = "\n".join(f"- {os.path.basename(p)}: {err}" for p, err in errors)
            QMessageBox.warning(
                self, "Some files failed to delete",
                f"{len(deleted)} of {len(to_delete)} sent to the Recycle Bin.\n\nFailed:\n{details}",
            )
        else:
            # Success needs no extra click: the rows are already gone from the list.
            self.status.showMessage(f"Sent {len(deleted)} file(s) to the Recycle Bin.", 8000)

    def _drop_trashed_books(self, trashed: list[EpubBook]) -> None:
        """Removes books whose files were just sent to the Recycle Bin from
        the list (shared by Delete Files (Recycle Bin) and Find Duplicates)."""
        trashed_ids = {id(b) for b in trashed}
        self.books = [b for b in self.books if id(b) not in trashed_ids]
        self._rebuild_table()
        self._refresh_status()

    def find_duplicates(self) -> None:
        """Repair > Find Duplicates: reviews ALL loaded books (not just the
        selection, since a copy can be anywhere in the list) for the same
        book more than once -- see core/epub_duplicates.py. A review aid:
        nothing is selected or changed unless the user picks an action."""
        books = [b for b in self.books if not b.load_error]
        if len(books) < 2:
            QMessageBox.information(self, "Find Duplicates", "Open at least two books first.")
            return
        by_path = {os.path.normcase(os.path.abspath(b.path)): b for b in books}

        def trash(path: str) -> None:
            # A book with unsaved edits is never trashed from here: removing
            # it would silently throw the edits away.
            book = by_path.get(os.path.normcase(os.path.abspath(path)))
            if book is not None and book.dirty:
                raise TrashError("has unsaved changes -- save or discard them first (File > Save All)")
            move_to_trash(path)

        dirty = sum(1 for b in books if b.dirty)
        intro = (
            f"{dirty} book(s) have unsaved changes; those can't be moved to the Recycle Bin from here "
            "(titles and authors shown include the unsaved edits)." if dirty else ""
        )
        run_find_duplicates(
            self, books, find_duplicate_groups, EPUB_DUPLICATE_COLUMNS,
            dismiss_store=JsonDismissStore(_duplicates_dismissed_path()),
            on_select_in_list=self._select_books, on_trashed=self._drop_trashed_books,
            trash=trash, intro_text=intro,
            none_found_message="No possible duplicates found among the loaded books.",
            cancellable=True,
        )

    def refresh_list(self) -> None:
        """Re-scans the folders your currently-loaded books live in
        (picking up new files added there since you loaded), then
        re-reads metadata for everything still present. The previous
        version only re-read the exact same files already in the list --
        if nothing about those specific files had changed on disk, the
        table redrew identically and could look like the button did
        nothing, even when it had genuinely just found no changes.

        Doesn't discover a brand-new subfolder you haven't loaded
        anything from yet (only folders already represented in your
        current list get scanned, non-recursively) -- use Open Folder
        for that. A file that's disappeared from disk is dropped
        from the list (only files still present are shown).

        Discards unsaved in-memory edits (with confirmation first) and
        clears the undo stack, since its entries would reference book
        objects this replaces."""
        if not self.books:
            self.status.showMessage("Refresh List: nothing is loaded yet. Open a folder or files first.", 6000)
            return
        if self._has_unsaved_changes() and not self._confirm_discard(
            "refresh the list"
        ):
            return

        existing_paths = [os.path.normpath(b.path) for b in self.books]
        recursive = app_settings.load_include_subfolders()
        new_paths = [
            os.path.normpath(p) for p in run_busy(
                self, "Looking for new files...", find_new_files_in_loaded_folders,
                existing_paths, lambda folder: find_epubs([folder], recursive),
            )
        ]
        present_paths = run_busy(
            self, "Checking loaded files...", lambda: [p for p in existing_paths if os.path.exists(p)],
        )
        removed_count = len(existing_paths) - len(present_paths)

        # Re-reading every book is real per-book work (unzip + parse the
        # OPF) -- it used to run with no progress at all, so refreshing a
        # large library froze the window. Not cancellable: the old list
        # is being replaced, so stopping halfway would drop books.
        reloaded: list[EpubBook] = []
        old_by_path = {os.path.normpath(b.path): b for b in self.books}

        def _reload(path: str, _i: int) -> None:
            try:
                reloaded.append(EpubBook(path))
            except Exception:  # noqa: BLE001 - one bad file must not abort the refresh
                # Keep the previous object for a file that was already in
                # the list; a brand-new file that can't even be opened is skipped.
                old = old_by_path.get(path)
                if old is not None:
                    reloaded.append(old)

        run_with_progress(
            self, present_paths + new_paths, _reload,
            "Refreshing...", threshold=3, cancellable=False,
            label_for=lambda path: f"Loading: {os.path.basename(path)}",
        )
        self.books = reloaded
        self.undo_manager = UndoManager(max_entries=UNDO_MAX_ENTRIES)
        self.undo_act.setEnabled(False)
        self._rebuild_table()
        self._refresh_status()
        self._on_selection_changed()  # old selection referenced now-replaced book objects

        gone = f" {removed_count} file(s) no longer on disk were removed from the list." if removed_count else ""
        if new_paths:
            QMessageBox.information(
                self, "Refreshed", f"Found {len(new_paths)} new file(s) and reloaded everything else.{gone}"
            )
        else:
            QMessageBox.information(
                self, "Refreshed", f"No new files found. Reloaded everything from disk.{gone}"
            )

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def save_changed(self) -> None:
        # Apply whatever's currently ticked/typed in the bulk-edit panel
        # first -- otherwise a pending panel edit that was never explicitly
        # Applied would be silently invisible to Save, since typing into a
        # field only stages it in the panel, it doesn't touch the book's
        # actual in-memory metadata until Apply runs. Safe to call
        # unconditionally: it's a no-op if nothing's checked, or if nothing
        # is currently selected in the table (see _apply_bulk_edit's guard).
        try:
            self.tag_panel.apply_bulk_edit()
            self._save_changed_among(self.books)
        except Exception as exc:  # noqa: BLE001 - never a silent Save All
            self._save_all_crashed(exc)

    def _save_all_crashed(self, exc: Exception) -> None:
        crash_dialog.report_exception(exc, "Save All stopped because of an unexpected error")
        self.status.showMessage(f"Save All stopped because of an unexpected error: {exc}", 15000)
        try:
            self._rebuild_table()
            self._refresh_status()
        except Exception:  # noqa: BLE001 - the report above matters more than a repaint
            pass

    def save_selected_books(self, books: list[EpubBook]) -> None:
        """Right-click > Save Selected (N): the very same flow as File > Save All (confirmation, progress,
        failure report), restricted to these books."""
        self.tag_panel.apply_bulk_edit()  # a pending panel edit counts, exactly as for Save All
        wanted = {id(b) for b in books}
        self._save_changed_among([b for b in self.books if id(b) in wanted])

    def _save_changed_among(self, candidates: list[EpubBook]) -> None:
        """Save All's body: saves the changed books among `candidates` (all loaded books for Save All)."""
        all_dirty = [b for b in candidates if b.dirty and not b.load_error]
        # Books that already failed to save last time are excluded from
        # this automatic sweep -- some causes (a path that's simply too
        # long for Windows, for instance) are permanent properties of
        # the file, not transient problems, so blindly re-attempting
        # them on every single Save click just repeats the same failure
        # forever with no way to make progress. They're still flagged
        # "SAVE FAILED" in the Status column the whole time (see
        # _update_status_cell), and double-clicking that cell retries
        # just that one book explicitly once you believe the underlying
        # problem is actually fixed.
        dirty_books = [b for b in all_dirty if not b.save_error]
        previously_failed = len(all_dirty) - len(dirty_books)

        load_error_names = [os.path.basename(b.path) for b in candidates if b.dirty and b.load_error]
        if not dirty_books:
            if previously_failed:
                reason = (f"Nothing to save: {previously_failed} changed book(s) already failed to save and are "
                          "skipped to avoid repeating the same error")
                QMessageBox.information(
                    self, "Nothing to save",
                    f"{previously_failed} book(s) still have unsaved changes, but already "
                    "failed to save and are being skipped to avoid repeating the same "
                    "error. Double-click a book's \"SAVE FAILED\" status to retry it "
                    "once you believe the problem is fixed.",
                )
            else:
                reason = nothing_to_save_reason(len(load_error_names), load_error_names)
                QMessageBox.information(self, "Nothing to save", reason)
            self.status.showMessage(reason, 15000)
            append_save_log(os.path.dirname(crash_log.log_path()), history.history_enabled(),
                            SaveReport(nothing=reason))
            return

        skipped_line = ""
        if previously_failed:
            failed_before = [os.path.basename(b.path) for b in all_dirty if b.save_error]
            shown = ", ".join(failed_before[:5]) + (f" and {len(failed_before) - 5} more" if len(failed_before) > 5 else "")
            skipped_line = (f"{previously_failed} book(s) skipped because they failed to save earlier "
                            f"(double-click a \"SAVE FAILED\" status to retry): {shown}")
        reply = QMessageBox.question(
            self,
            "Overwrite original files?",
            f"This overwrites {len(dirty_books)} original EPUB file(s). The program keeps no copy of the old files.\n"
            + (f"{previously_failed} changed book(s) that failed to save earlier are skipped.\n"
               if previously_failed else "")
            + "To keep the originals, choose No and use File > Save As. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        errors = self._save_books(dirty_books, output_folder=None)
        self._rebuild_table()
        self._refresh_status()
        self._on_selection_changed()  # panel could be showing stale data from before this save
        report = SaveReport(skipped_load_errors=load_error_names)
        report.failed = [(os.path.basename(path), message) for path, message in errors]
        report.saved = len(dirty_books) - len(errors)
        failed_names = {name for name, _reason in report.failed}
        report.still_dirty = files_still_dirty(
            dirty_books, lambda b: b.dirty, lambda b: os.path.basename(b.path) in failed_names,
            lambda b: os.path.basename(b.path))
        report.saved -= len(report.still_dirty)
        status_line = report.status_line()
        if previously_failed:
            status_line += f", {previously_failed} skipped (failed to save earlier)"
        self.status.showMessage(status_line, 30000)
        append_save_log(os.path.dirname(crash_log.log_path()), history.history_enabled(), report)
        extra = [line for line in report.problem_lines()[len(report.failed):]]
        if skipped_line:
            extra.append(skipped_line)
        self._report_save_result(len(dirty_books), errors, in_place=True, extra_problems=extra)

    def retry_save(self, book: EpubBook) -> None:
        """Explicitly retries saving one book that previously failed --
        the one case where re-attempting a save_error book IS wanted,
        bypassing save_changed()'s automatic skip. Triggered by
        double-clicking a "SAVE FAILED" status cell (see
        _on_cell_double_clicked)."""
        errors = self._save_books([book], output_folder=None)
        self._refresh_row_full(book)
        self._refresh_status()
        self._on_selection_changed()
        self._report_save_result(1, errors, in_place=True)

    def save_as_copies(self) -> None:
        # Same reasoning as save_changed() -- apply pending panel edits
        # first, so "Save As Copy" can't silently export without them either.
        self.tag_panel.apply_bulk_edit()

        changed_books = [b for b in self.books if not b.load_error]
        if not changed_books:
            QMessageBox.information(self, "Nothing to save", "No books loaded.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Choose Output Folder")
        if not folder:
            return
        errors = self._save_books(changed_books, output_folder=folder)
        self._rebuild_table()
        self._refresh_status()
        self._on_selection_changed()  # panel could be showing stale data from before this save
        self._report_save_result(len(changed_books), errors, in_place=False)

    def _save_books(self, books: list[EpubBook], output_folder: str | None) -> list[tuple[str, str]]:
        errors: list[tuple[str, str]] = []
        taken: set[str] = set()  # copies already claimed in output_folder this run

        def _step(book: EpubBook, _index: int) -> None:
            try:
                if output_folder:
                    # Same basename from different subfolders (or an
                    # existing file there) gets " (2)" instead of overwriting.
                    stem, ext = os.path.splitext(os.path.basename(book.path))
                    out_path = unique_path(output_folder, stem, ext, taken)
                    taken.add(os.path.normcase(os.path.abspath(out_path)))
                    book.save(out_path)
                    # Save As Copy doesn't touch this book's own file, so
                    # a past save_error here (from an earlier in-place
                    # save attempt) says nothing about whether THIS book
                    # is still a problem -- leave it as-is either way.
                else:
                    book.save()
                    # Re-check against what's actually on disk now -- confirms
                    # any fixes (or the always-promised mimetype correction)
                    # really took effect, rather than trusting the pre-save
                    # snapshot. Only meaningful for the in-place overwrite:
                    # a "Save As Copy" doesn't change this book's own file,
                    # so its validation status is unaffected either way.
                    book.revalidate()
                    book.save_error = ""
            except (EpubError, OSError) as exc:
                message = describe_save_error(exc)
                errors.append((book.path, message))
                if not output_folder:
                    book.save_error = message
            except Exception as exc:  # noqa: BLE001 - surface unexpected errors, don't crash
                message = traceback.format_exc(limit=2)
                errors.append((book.path, message))
                crash_dialog.report_exception(exc, "Save All hit an unexpected error")
                if not output_folder:
                    book.save_error = message

        label = "Saving copies…" if output_folder else "Saving books…"
        run_with_progress(
            self, books, _step, label,
            threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda book: f"Saving: {os.path.basename(book.path)}",
        )
        return errors

    def _show_journal_notice(self) -> None:
        """A History journal write that failed (once per run) goes to the
        status bar; the save itself went on regardless."""
        notice = history.take_notice()
        if notice:
            self.status.showMessage(notice, 15000)

    def _report_save_result(
        self, attempted: int, errors: list[tuple[str, str]], in_place: bool, extra_problems: list[str] | None = None,
    ) -> None:
        self._show_journal_notice()
        if extra_problems:
            # Skipped load errors / files left marked unsaved without an error: named, never silent.
            QMessageBox.warning(self, "Save report", "\n".join(extra_problems))
        if not errors:
            QMessageBox.information(self, "Saved", f"Successfully saved {attempted} file(s).")
            return
        details = "\n".join(f"- {os.path.basename(p)}: {err}" for p, err in errors)
        flag_note = (
            "\n\nFailed file(s) are now flagged \"SAVE FAILED\" in the Status column "
            "(hover for the error) so you don't need to re-save everything just to "
            "see this again."
            if in_place else ""
        )
        QMessageBox.warning(
            self,
            "Some files failed to save",
            f"{attempted - len(errors)} of {attempted} saved successfully.\n\n"
            f"Failed:\n{details}{flag_note}",
        )

    # ------------------------------------------------------------------
    # Rename / export by metadata pattern
    # ------------------------------------------------------------------

    def open_rename_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to rename)."
            )
            return

        # redactor_common's shared Rename/Export dialog, generalized from
        # this app's own RenameDialog (retired 2026-09-23). The values
        # dict already carries the legacy %tags%/%pub_year%... keys, so
        # old saved patterns still render.
        dialog = RenamePatternDialog(
            target_books, PLACEHOLDERS,
            lambda book: placeholder_values(book.metadata),
            lambda book: book.path,
            pattern_history=app_settings.load_pattern_history(),
            default_pattern=app_settings.load_last_pattern(DEFAULT_PATTERN),
            item_noun="book",
            zero_pad_field="series_index",
            zero_pad_label="Zero-pad series number to:",
            ascii_only=app_settings.load_ascii_filenames(),
            on_ascii_only_changed=app_settings.save_ascii_filenames,
            zero_pad_initial=app_settings.load_rename_zero_pad(),
            on_zero_pad_changed=app_settings.save_rename_zero_pad,
            library_root=app_settings.load_library_root(),
            on_library_root_changed=app_settings.save_library_root,
            parent=self,
        )
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        # Only patterns actually applied get remembered, not every
        # keystroke while experimenting.
        app_settings.save_pattern_used(dialog.pattern_edit.text())
        if dialog.is_move_mode():
            self.perform_move_into_folders(dialog.planned_moves())
            return
        self.perform_rename_export(dialog.planned_renames(), export=dialog.is_export_mode())

    def perform_move_into_folders(self, planned: list) -> None:
        """The dialog's third mode: moves each book's file into the folder
        tree planned under the library root (redactor_common's
        run_planned_moves: progress, per-file errors, created folders,
        the tidy-up question) and points the books at their new paths.
        Recorded in the rename log as one batch, so File > Undo Last Rename
        moves everything back. Unsaved edits stay unsaved: moving a file
        doesn't touch its content, and the book keeps its in-memory state."""
        summary = run_planned_moves(
            self, planned, copy=False, rename_log=_rename_log(), label="Move into folders",
        )
        for book, _old_path, new_path in summary.done:
            book.path = new_path
        if summary.done:
            self._rebuild_table()
            self._refresh_status()

    def perform_rename_export(self, planned: list[tuple[EpubBook, str, str]], export: bool) -> None:
        """Rename in place, or export renamed copies, for the dialog's
        planned (book, old_path, new_path) list -- new paths are already
        collision-free (the shared dialog runs unique_path() across the
        whole batch).

        For "rename in place": a book with unsaved metadata edits is saved
        first, so the new filename always matches what's actually inside
        the file, not a stale on-disk value.

        For "export": EpubBook.save(new_path) writes the book's *current*
        in-memory metadata into the new file regardless of the dirty flag
        and leaves the original book's own path/dirty state alone -- so
        exporting never touches originals.

        Physical rename/export is deliberately NOT covered by Undo --
        see core/undo.py.
        """
        errors: list[str] = []
        succeeded = 0
        renamed: list[tuple[str, str]] = []

        def _step(item: tuple[EpubBook, str, str], _i: int) -> None:
            nonlocal succeeded
            book, old_path, new_path = item
            try:
                if export:
                    if os.path.lexists(new_path):  # it appeared after the preview
                        raise FileExistsError(new_path)
                    book.save(new_path)
                else:
                    if os.path.normcase(os.path.abspath(old_path)) == os.path.normcase(os.path.abspath(new_path)):
                        succeeded += 1
                        return
                    if book.dirty:
                        book.save()  # embed current metadata before renaming
                    previous = book.path
                    execute_move(book.path, new_path)  # never overwrites, also not on Linux
                    book.path = new_path
                    renamed.append((previous, new_path))
                succeeded += 1
            except FileExistsError:
                errors.append(f"{os.path.basename(old_path)}: {os.path.basename(new_path)} already exists. Nothing was replaced.")
            except (EpubError, OSError) as exc:
                errors.append(f"{os.path.basename(old_path)}: {exc}")
            except Exception:  # noqa: BLE001 - one bad book must not abort the batch (as in _save_books)
                errors.append(f"{os.path.basename(old_path)}: {traceback.format_exc(limit=2)}")

        run_with_progress(
            self, planned, _step, "Exporting books…" if export else "Renaming books…",
            threshold=LOAD_PROGRESS_THRESHOLD,
            label_for=lambda item: f"{'Exporting' if export else 'Renaming'}: {os.path.basename(item[1])}",
        )
        _rename_log().record("Rename by Pattern", renamed)

        self._rebuild_table()
        self._refresh_status()
        self._show_journal_notice()

        total = len(planned)
        if not errors:
            verb = "Exported" if export else "Renamed"
            QMessageBox.information(self, "Done", f"{verb} {succeeded} of {total} file(s).")
        else:
            QMessageBox.warning(
                self,
                "Some files failed",
                f"{succeeded} of {total} succeeded.\n\nFailed: {summarize_errors(errors)}",
            )

    # ------------------------------------------------------------------
    # Redact
    # ------------------------------------------------------------------

    @staticmethod
    def _last_rename_pattern() -> str:
        """The most recently applied Rename/Export pattern ("" if none):
        the Redact recipe's Rename step pattern fallback."""
        names, _paths = split_pattern_history(app_settings.load_pattern_history())
        return names[0] if names else ""

    @staticmethod
    def _last_path_pattern() -> str:
        """The most recent saved pattern with a / in it ("" if none): the
        Redact recipe's folder-path step default."""
        _names, paths = split_pattern_history(app_settings.load_pattern_history())
        return paths[0] if paths else ""

    @staticmethod
    def _pattern_trail() -> list[str]:
        """The pattern history for the recipe editor's pattern trail,
        newest first (filename patterns, then folder patterns)."""
        names, paths = split_pattern_history(app_settings.load_pattern_history())
        return names + paths

    def _sample_placeholder_values(self) -> dict[str, str] | None:
        """The first loaded book's placeholder values for the editor's
        pattern previews (None -> the built-in sample)."""
        for book in self.books:
            if not book.load_error and book.metadata.title:
                return placeholder_values(book.metadata)
        return None

    def _redact_catalogue(self):
        return build_catalogue(
            self._last_rename_pattern(), self._last_path_pattern(),
            history=self._pattern_trail, sample=self._sample_placeholder_values,
        )

    def _redact_recipe(self):
        return recipe_from_setting(app_settings.load_redact_recipe(), self._redact_catalogue())

    def edit_redact_recipe(self) -> None:
        """Edit > Edit Redact Recipe...: the shared recipe editor over
        this app's steps; the result is stored in the settings file."""
        catalogue = self._redact_catalogue()
        recipe = self._redact_recipe()
        if not app_settings.load_redact_recipe().strip():
            # Never saved: show today's patterns filled in, so OK pins them
            # (later Rename/Export changes then don't steer Redact).
            recipe = pin_pattern_options(recipe, catalogue)
        dialog = RecipeEditorDialog(catalogue, recipe, self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            app_settings.save_redact_recipe(recipe_to_setting(dialog.recipe()))

    def _redact_env(self) -> RedactEnv:
        """What one run's steps share (see core/redact_steps.py). redactor_common's run_redact runs every book on a
        worker thread, so the lookups are plain direct calls (`net` stays at its default): the call_in_background
        helper only works ON the GUI thread."""
        return RedactEnv(
            rename_log=_rename_log(),
            library_root=app_settings.load_library_root(),
            ascii_only=app_settings.load_ascii_filenames(),
            zero_pad=app_settings.load_rename_zero_pad(),
            junk_hashes=self._junk_cover_hashes,
            make_cover=generate_cover_image,
            image_size=cover_quality.image_size,
            openlibrary_local=app_settings.load_open_library_database(),
            isfdb_local=app_settings.load_isfdb_database(),
        )

    def _redact_targets(self) -> list[EpubBook]:
        """The selected books, else -- after asking -- every loaded book.
        (Unlike the other batch actions, nothing selected is not an error:
        Redact is meant to be one click on a whole library.) Books that
        failed to load are included so the report can say they were skipped."""
        targets = self._books_for_rows(self._selected_rows(), exclude_errors=False)
        if targets:
            return targets
        if not self.books:
            QMessageBox.information(self, "No books loaded", "Open some books first.")
            return []
        reply = QMessageBox.question(
            self, "Redact all books?",
            f"Nothing is selected. Redact all {len(self.books)} loaded book(s)?\n\n"
            "Each book is repaired and saved in place; the original goes to the Recycle Bin.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        return list(self.books) if reply == QMessageBox.StandardButton.Yes else []

    def redact_books(self) -> None:
        """Edit > Redact (Ctrl+Shift+E): runs the saved recipe on the
        targets through redactor_common's engine (progress, cancel, results
        with Needs review). A book with unsaved edits is skipped and named
        in the report, never overwritten; so is one that failed to load or
        is DRM-protected. Redact is not on the Undo stack -- the Recycle Bin
        copy of each original is the undo (and Undo Last Rename for renames
        and moves) -- so the stack is cleared, like Refresh List does, rather
        than left pointing at books that were just reloaded."""
        targets = self._redact_targets()
        if not targets:
            return
        unsaved = [b for b in targets if b.dirty and not b.stamp_only_dirty and not b.load_error]
        if unsaved and QMessageBox.question(
            self, "Unsaved changes",
            f"{len(unsaved)} of the {len(targets)} book(s) have unsaved edits. Redact works on the saved "
            "files, so those will be skipped (and listed in the report). Continue with the rest?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return

        env = self._redact_env()
        env.begin()
        catalogue = run_catalogue(self._last_rename_pattern(), self._last_path_pattern())
        report = run_redact_dialog(
            self, targets, recipe_for_run(self._redact_recipe()), catalogue,
            make_context=lambda book: EpubCtx(book, env),
            describe=lambda book: os.path.basename(book.path),
            title="Redact", show_results=False,
            finalize=save_finalize, finalize_label="Save",
        )
        env.flush_log()
        self.undo_manager = UndoManager(max_entries=UNDO_MAX_ENTRIES)
        self.undo_act.setEnabled(False)
        self.redo_act.setEnabled(False)
        self._reload_redacted(env.touched)
        self._show_journal_notice()
        if report is not None:
            RedactResultsDialog(
                report, self, title="Redact results",
                header="Each changed book was saved in place and its original is in the Recycle Bin: "
                       "restore it from there to undo. File > Undo Last Rename reverses renames and moves.",
                extra_notes=env.notes_text().splitlines(),
            ).exec()

    def _reload_redacted(self, touched: dict) -> None:
        """Points the list at what Redact wrote: every book in `touched`
        (live book -> its final path) is re-read from disk, so the table
        shows the saved metadata, cover and path."""
        if not touched:
            return
        selected = self._currently_selected_books()
        fresh: dict[EpubBook, EpubBook] = {}

        def _reload(item: tuple[EpubBook, str], _i: int) -> None:
            live, path = item
            fresh[live] = EpubBook(path)  # a file that can't be read shows as a load error

        run_with_progress(
            self, list(touched.items()), _reload, "Reloading…",
            threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False,
            label_for=lambda item: f"Loading: {os.path.basename(item[1])}",
        )
        self.books = [fresh.get(book, book) for book in self.books]
        self._rebuild_table()
        self._select_books([fresh.get(book, book) for book in selected])
        self._refresh_status()
        self._on_selection_changed()

    # ------------------------------------------------------------------
    # Google Books lookup
    # ------------------------------------------------------------------

    def open_google_books_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to look up)."
            )
            return

        dialog = GoogleBooksDialog(target_books, self)
        if dialog.exec() != GoogleBooksDialog.DialogCode.Accepted:
            return

        metadata_changes = dialog.accepted_metadata()  # row index -> {field_key: value}
        cover_changes = dialog.accepted_covers()  # row index -> (image_bytes, mime)
        if not metadata_changes and not cover_changes:
            return

        # Per-field review before anything is actually applied -- covers
        # are a separate, visual thing (not reviewed field-by-field
        # here), only the text metadata goes through this. Skips itself
        # entirely if nothing found would overwrite an existing,
        # different value; see resolve_overwrite_conflicts()'s own
        # docstring. None means the user cancelled the review outright,
        # which aborts applying the cover changes too, not just metadata.
        if metadata_changes:
            metadata_changes = resolve_overwrite_conflicts(self, target_books, metadata_changes, _field_label)
            if metadata_changes is None:
                return
        if not metadata_changes and not cover_changes:
            return

        affected_rows = set(metadata_changes) | set(cover_changes)
        affected_books = [target_books[row] for row in affected_rows]
        self._push_undo("Import metadata from Google Books", affected_books)
        for row, fields in metadata_changes.items():
            target_books[row].apply_metadata(fields)
        for row, (image_bytes, mime) in cover_changes.items():
            target_books[row].set_cover(image_bytes, mime)
        self._refresh_rows_full(affected_books)

        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel may be showing a field this just changed
        QMessageBox.information(
            self, "Applied",
            f"Applied Google Books data to {len(affected_books)} book(s). Remember to save.",
        )

    # ------------------------------------------------------------------
    # Validation / fixes
    # ------------------------------------------------------------------

    def open_validation_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to validate)."
            )
            return
        self._show_validation_dialog(target_books)

    def _show_validation_dialog(self, books: list[EpubBook]) -> None:
        """Shared by the toolbar action (selection/all) and double-clicking
        a single book's Status cell. apply_fixes() is deliberately NOT
        pushed to Undo -- see EpubBook.apply_fixes for why."""
        dialog = ValidationDialog(books, self)
        dialog.exec()  # fixes (if any) are applied live inside the dialog
        self._refresh_rows_full(books)
        self._refresh_status()
        self._on_selection_changed()  # a language/id fix can affect a bulk-edit panel field

    # ------------------------------------------------------------------
    # Parse filename -> metadata
    # ------------------------------------------------------------------

    def open_filename_parse_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to parse)."
            )
            return

        dialog = FilenameParseDialog(target_books, self)
        if dialog.exec() != FilenameParseDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> {field_key: value}
        if not changes:
            return

        # Same per-field review as the lookups: a parsed value that would
        # overwrite a different existing one (e.g. a %genre% pattern over
        # genre tags a book already has) starts unticked. Skips itself
        # when nothing would be overwritten. None = cancelled outright.
        changes = resolve_overwrite_conflicts(self, target_books, changes, _field_label)
        if not changes:
            return

        affected_books = [target_books[i] for i in changes]
        self._push_undo("Parse filename to metadata", affected_books)
        for i, field_values in changes.items():
            target_books[i].apply_metadata(field_values)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel was showing stale data for these fields

    # ------------------------------------------------------------------
    # Scan content for metadata
    # ------------------------------------------------------------------

    def open_content_scan_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to scan)."
            )
            return

        dialog = ContentScanDialog(target_books, self)
        if dialog.exec() != ContentScanDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> {field_key: value}
        if not changes:
            return

        affected_books = [target_books[i] for i in changes]
        self._push_undo("Scan content for metadata", affected_books)
        for i, field_values in changes.items():
            target_books[i].apply_metadata(field_values)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel was showing stale data for these fields
        QMessageBox.information(
            self, "Applied", f"Applied scanned metadata to {len(changes)} book(s). Remember to save."
        )

    # ------------------------------------------------------------------
    # Suggest genres
    # ------------------------------------------------------------------

    def open_genre_suggest_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to suggest genres for)."
            )
            return

        dialog = GenreSuggestDialog(target_books, app_settings.load_genres(), self)
        if dialog.exec() != GenreSuggestDialog.DialogCode.Accepted:
            return

        # Add-only: merged into each book's Genre field as it is now,
        # never a replacement value, so no existing genre tag is lost.
        changes: list[tuple[EpubBook, str]] = []
        for index, genres in dialog.accepted_additions().items():
            book = target_books[index]
            merged = add_genres(book.metadata.tags_str, genres)
            if merged != book.metadata.tags_str:
                changes.append((book, merged))
        if not changes:
            return

        affected_books = [book for book, _tags in changes]
        self._push_undo("Suggest genres", affected_books)
        for book, tags in changes:
            book.apply_metadata({"tags_str": tags})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel was showing stale data for the Genre field
        QMessageBox.information(
            self, "Applied", f"Added genres to {len(changes)} book(s). Remember to save."
        )

    # ------------------------------------------------------------------
    # Look up via Calibre
    # ------------------------------------------------------------------

    def open_calibre_lookup_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to look up)."
            )
            return

        dialog = CalibreLookupDialog(target_books, self)
        if dialog.exec() != CalibreLookupDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> {field_key: value}
        if not changes:
            return

        # Per-field review before anything is actually applied -- skips
        # itself entirely if nothing found would overwrite an existing,
        # different value; see resolve_overwrite_conflicts()'s own
        # docstring. Returns None if the user cancelled outright.
        changes = resolve_overwrite_conflicts(self, target_books, changes, _field_label)
        if changes is None:
            return
        if not changes:
            return

        affected_books = [target_books[i] for i in changes]
        self._push_undo("Look up via Calibre", affected_books)
        for i, field_values in changes.items():
            target_books[i].apply_metadata(field_values)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel was showing stale data for these fields
        QMessageBox.information(
            self, "Applied", f"Applied Calibre metadata to {len(changes)} book(s). Remember to save."
        )

    # ------------------------------------------------------------------
    # Case Conversion
    # ------------------------------------------------------------------

    def open_case_conversion_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to convert)."
            )
            return

        dialog = CaseConversionDialog(
            target_books, [(key, label) for key, label, _multiline in FIELDS],
            lambda book, key: getattr(book.metadata, key, "") or "",
            lambda book: os.path.basename(book.path),
            is_excluded=lambda book: bool(book.load_error), item_noun="book", parent=self,
        )
        if dialog.exec() != CaseConversionDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> new value
        if not changes:
            return

        field_key = dialog.result_field_key()
        affected_books = [target_books[i] for i in changes]
        self._push_undo("Case conversion", affected_books)
        for i, new_value in changes.items():
            target_books[i].apply_metadata({field_key: new_value})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel may be showing the field this just changed

    # ------------------------------------------------------------------
    # Remove Running Headers and Page Numbers
    # ------------------------------------------------------------------

    def open_page_headers_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(self, "No books", "Open some books first (or select the ones to check).")
            return
        dialog = PageHeadersDialog(target_books, self)
        if dialog.exec() != PageHeadersDialog.DialogCode.Accepted:
            return
        plans = dialog.accepted_plans()  # book index -> plan
        if not plans:
            return
        from core.page_headers import apply_page_furniture

        # Not on the Undo stack, like the other structural repairs: nothing is written until the books are saved.
        # Save All then overwrites the file and keeps no copy.
        affected_books = [target_books[i] for i in plans]
        for i, plan in plans.items():
            apply_page_furniture(target_books[i], plan)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()

    # ------------------------------------------------------------------
    # Strip HTML from Description
    # ------------------------------------------------------------------

    def open_strip_description_html_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to check)."
            )
            return

        dialog = StripDescriptionHtmlDialog(target_books, self)
        if dialog.exec() != StripDescriptionHtmlDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> new (stripped) description
        if not changes:
            return

        affected_books = [target_books[i] for i in changes]
        self._push_undo("Strip HTML from Description", affected_books)
        for i, new_value in changes.items():
            target_books[i].apply_metadata({"description": new_value})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()

    # ------------------------------------------------------------------
    # Author Sort Conversion
    # ------------------------------------------------------------------

    def open_author_sort_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to convert)."
            )
            return

        dialog = AuthorSortDialog(target_books, self)
        if dialog.exec() != AuthorSortDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> new value
        if not changes:
            return

        field_key = dialog.result_field_key()
        affected_books = [target_books[i] for i in changes]
        self._push_undo("Author Sort conversion", affected_books)
        for i, new_value in changes.items():
            target_books[i].apply_metadata({field_key: new_value})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel may be showing the field this just changed

    # ------------------------------------------------------------------
    # Clean Up Authors
    # ------------------------------------------------------------------

    def open_author_clean_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to clean up)."
            )
            return

        dialog = AuthorCleanDialog(target_books, self)
        if dialog.exec() != AuthorCleanDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # book index -> {"authors_str", "author_sort_str"}
        if not changes:
            return

        affected_books = [target_books[i] for i in changes]
        self._push_undo("Clean up authors", affected_books)
        for i, values in changes.items():
            target_books[i].apply_metadata(values)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()  # the panel may be showing these fields

    # ------------------------------------------------------------------
    # Rebuild Manifest
    # ------------------------------------------------------------------

    def open_manifest_rebuild_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to check)."
            )
            return

        dialog = ManifestRebuildDialog(target_books, self)
        if dialog.exec() != ManifestRebuildDialog.DialogCode.Accepted:
            return

        indices = dialog.accepted_book_indices()
        if not indices:
            return

        # rebuild_manifest() acts directly on the book, similar to
        # apply_fixes() -- not pushed to Undo, same convention and same
        # reasoning: a structural repair, not user-authored content. The
        # dialog's own upfront confirmation (listing exactly what will
        # be removed) is the safeguard here instead.
        affected_books = [dialog.books[i] for i in indices]
        removed_counts: list[int] = []

        # Re-validates each book against its file on disk: per-book I/O.
        run_with_progress(
            self, affected_books, lambda book, _i: removed_counts.append(len(book.rebuild_manifest())),
            "Rebuilding manifests…", threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False,
            label_for=lambda book: f"Rebuilding: {os.path.basename(book.path)}",
        )
        total_removed = sum(removed_counts)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()
        QMessageBox.information(
            self, "Manifest Rebuilt",
            f"Removed {total_removed} broken manifest reference(s) across "
            f"{len(affected_books)} book(s). Remember to save.",
        )

    def open_manifest_dedupe_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to check)."
            )
            return

        dialog = ManifestDedupeDialog(target_books, self)
        if dialog.exec() != ManifestDedupeDialog.DialogCode.Accepted:
            return

        indices = dialog.accepted_book_indices()
        if not indices:
            return

        # dedupe_manifest_ids() acts directly on the book, same
        # convention as rebuild_manifest()/repair_guide_references(): a
        # structural repair, not user-authored content, not pushed to
        # Undo -- the dialog's own upfront listing is the safeguard.
        affected_books = [dialog.books[i] for i in indices]
        renamed_counts: list[int] = []
        run_with_progress(
            self, affected_books, lambda book, _i: renamed_counts.append(len(book.dedupe_manifest_ids())),
            "Deduplicating manifest IDs…", threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False,
            update_every=25,
        )
        total_renamed = sum(renamed_counts)
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()
        QMessageBox.information(
            self, "Manifest IDs Deduplicated",
            f"Renamed {total_renamed} duplicate manifest id(s) across "
            f"{len(affected_books)} book(s). Remember to save.",
        )

    # ------------------------------------------------------------------
    # Compress Images (Lossy)
    # ------------------------------------------------------------------

    def open_compress_images_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to compress)."
            )
            return

        dialog = CompressImagesDialog(target_books, self)
        if dialog.exec() != CompressImagesDialog.DialogCode.Accepted:
            return

        indices = dialog.accepted_book_indices()
        if not indices:
            return

        quality = dialog.quality()
        affected_books = [dialog.books[i] for i in indices]
        self._push_undo("Compress images (lossy)", affected_books)

        totals = {"compressed": 0, "skipped": 0, "original_bytes": 0, "new_bytes": 0}

        def _step(book: EpubBook, _index: int) -> None:
            for archive_path, _size in book.find_compressible_images():
                data = book.read_archive_file(archive_path)
                if data is None:
                    totals["skipped"] += 1
                    continue
                new_data = recompress_jpeg(data, quality)
                # Only keep it if it's actually smaller -- a JPEG that's
                # already efficient at this quality (or a fully-opaque
                # decode/re-encode round trip that happened to grow) is
                # left untouched rather than "compressed" into something
                # bigger.
                if new_data is None or len(new_data) >= len(data):
                    totals["skipped"] += 1
                    continue
                book.stage_image_replacement(archive_path, new_data)
                totals["original_bytes"] += len(data)
                totals["new_bytes"] += len(new_data)
                totals["compressed"] += 1

        run_with_progress(
            self, affected_books, _step, "Compressing images…",
            threshold=1, label_for=lambda book: f"Compressing: {os.path.basename(book.path)}",
        )
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()

        if totals["compressed"] == 0:
            QMessageBox.information(
                self, "Nothing Compressed",
                "No image ended up smaller at this quality -- nothing was changed.",
            )
            return
        saved = totals["original_bytes"] - totals["new_bytes"]
        skip_note = f" ({totals['skipped']} image(s) left unchanged)" if totals["skipped"] else ""
        QMessageBox.information(
            self, "Images Compressed",
            f"Compressed {totals['compressed']} image(s) across {len(affected_books)} book(s), "
            f"saving {format_size(saved)}{skip_note}. Remember to save.",
        )

    # ------------------------------------------------------------------
    # Repair Navigation
    # ------------------------------------------------------------------

    def open_nav_repair_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to check)."
            )
            return

        dialog = NavRepairDialog(target_books, self)
        if dialog.exec() != NavRepairDialog.DialogCode.Accepted:
            return

        indices = dialog.accepted_book_indices()
        if not indices:
            return

        # Structural repair, not user-authored content -- not pushed to
        # Undo, same convention as Rebuild Manifest. The dialog's own
        # upfront listing is the safeguard instead.
        affected_books = [dialog.books[i] for i in indices]
        totals = {"guide_refs": 0, "orphans": 0}

        def _step(book: EpubBook, _index: int) -> None:
            totals["guide_refs"] += len(book.repair_guide_references())
            totals["orphans"] += len(book.remove_orphaned_files())

        run_with_progress(
            self, affected_books, _step, "Repairing navigation…",
            cancellable=False, update_every=25,
        )
        total_guide_refs = totals["guide_refs"]
        total_orphans = totals["orphans"]
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()
        QMessageBox.information(
            self, "Navigation Repaired",
            f"Removed {total_guide_refs} broken guide reference(s) and staged "
            f"{total_orphans} orphaned file(s) for removal across {len(affected_books)} "
            f"book(s). Remember to save.",
        )

    # ------------------------------------------------------------------
    # Generate Table of Contents
    # ------------------------------------------------------------------

    def open_toc_generate_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to check)."
            )
            return

        dialog = TocGenerateDialog(target_books, self)
        if dialog.exec() != TocGenerateDialog.DialogCode.Accepted:
            return

        indices = dialog.accepted_book_indices()
        if not indices:
            return

        # Staged on the book (written on save), not pushed to Undo: a
        # structural repair, same convention as Repair Navigation. The
        # dialog's preview is the safeguard instead.
        work = [(dialog.books[i], dialog.entries_for(i)) for i in indices]
        done: list[EpubBook] = []
        errors: list[str] = []

        def _step(item: tuple, _index: int) -> None:
            book, entries = item
            try:
                stage_generated_toc_for(book, entries)
                done.append(book)
            except Exception as exc:  # noqa: BLE001 - one bad book must not abort the batch
                errors.append(f"{os.path.basename(book.path)}: {exc}")

        run_with_progress(
            self, work, _step, "Generating tables of contents…",
            cancellable=True, update_every=5,
            label_for=lambda item: f"Generating: {os.path.basename(item[0].path)}",
        )
        self._refresh_rows_full(done)
        self._refresh_status()
        self._on_selection_changed()
        message = f"Generated a table of contents for {len(done)} book(s). Remember to save."
        if errors:
            QMessageBox.warning(
                self, "Table of Contents", f"{message}\n\nFailed: {summarize_errors(errors)}"
            )
        else:
            QMessageBox.information(self, "Table of Contents Generated", message)

    # ------------------------------------------------------------------
    # Detect Missing Spaces
    # ------------------------------------------------------------------

    def open_missing_space_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to scan)."
            )
            return

        dialog = MissingSpaceDialog(target_books, self)
        if dialog.exec() != MissingSpaceDialog.DialogCode.Accepted:
            return

        changes = dialog.accepted_changes()  # [(book, field_key, new_value), ...]
        if not changes:
            return

        affected_books = list({id(book): book for book, _k, _v in changes}.values())
        self._push_undo("Detect Missing Spaces", affected_books)
        for book, field_key, new_value in changes:
            book.apply_metadata({field_key: new_value})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()

    # ------------------------------------------------------------------
    # Blank/Unknown Language Default
    # ------------------------------------------------------------------

    def open_open_library_settings_dialog(self) -> None:
        """Tools > Open Library Database...: where the offline lookup database
        is and how to build it from Open Library's dumps."""
        from gui.open_library_settings_dialog import OpenLibrarySettingsDialog

        OpenLibrarySettingsDialog(self).exec()

    def open_isfdb_settings_dialog(self) -> None:
        """Tools > ISFDB Database...: where the offline ISFDB lookup database
        is and how to build it from ISFDB's MySQL backup."""
        from gui.isfdb_settings_dialog import IsfdbSettingsDialog

        IsfdbSettingsDialog(self).exec()

    def open_preferences(self) -> None:
        """Tools > Preferences (Ctrl+,): redactor_common's dialog with this
        app's pages (gui/preferences.py). Each OK / Apply brings the live
        window in line with the keys just written."""
        dialog = preferences.make_dialog(self)
        dialog.applied.connect(self._on_preferences_applied)
        dialog.exec()

    def _on_preferences_applied(self, values: dict) -> None:
        # Text wrapping and performance logging are menu items only
        # (View / Tools), so the only live setting here is the language switch.
        if preferences.KEY_BLANK_LANGUAGE_ENABLED in values:
            self._update_blank_language_default_action_state()

    def _update_blank_language_default_action_state(self) -> None:
        enabled = app_settings.load_blank_language_default_enabled()
        self.set_default_language_act.setEnabled(enabled)
        self.set_default_language_act.setToolTip(
            "" if enabled else "This command is off. Turn it on in Tools > Preferences > Language."
        )

    def set_blank_languages_to_default(self) -> None:
        # No per-book review step, unlike every other batch operation in
        # this app -- a deliberate exception (see app_settings' own note
        # on the setting this reads), which is exactly why the Settings
        # -> Blank Language Default toggle exists: disabling it there
        # disables this QAction outright, so it can't be clicked by
        # accident by anyone who doesn't want that risk at all.
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to set)."
            )
            return

        code = app_settings.load_blank_language_default_code()
        affected_books: list[EpubBook] = []

        def _scan_step(book: EpubBook, _index: int) -> None:
            if is_blank_or_unknown_language(book.metadata.language):
                affected_books.append(book)

        run_with_progress(
            self, target_books, _scan_step, "Checking languages…",
            cancellable=False, update_every=25,
        )
        if not affected_books:
            QMessageBox.information(
                self, "Nothing to Do",
                "None of the selected book(s) have a blank or unrecognized language.",
            )
            return

        self._push_undo("Set default language", affected_books)
        for book in affected_books:
            book.apply_metadata({"language": code})
        self._refresh_rows_full(affected_books)
        self._refresh_status()
        self._on_selection_changed()
        QMessageBox.information(
            self, "Language Set",
            f'Set {len(affected_books)} book(s) with a blank or unrecognized language to "{code}".',
        )

    # ------------------------------------------------------------------
    # Number Series
    # ------------------------------------------------------------------

    def open_series_number_dialog(self) -> None:
        # Deliberately requires an explicit selection rather than falling
        # back to "all books" (unlike most other bulk actions) -- this one
        # assigns DIFFERENT values based on table order, so silently
        # numbering everything in whatever the full table's current order
        # happens to be is much more likely to be a mistake than a
        # deliberate choice.
        target_books = self._currently_selected_books()
        if not target_books:
            QMessageBox.information(
                self, "No books selected",
                "Select the books to number, in the order you want them numbered "
                "(sort or arrange the table first), then try again.",
            )
            return

        dialog = SeriesNumberDialog(target_books, self)
        if dialog.exec() != SeriesNumberDialog.DialogCode.Accepted:
            return

        values = dialog.result_values()  # book index -> new series_index value (books with a series only)
        if not values:
            self.status.showMessage("Number Series: none of the selected books has a Series, so nothing was numbered.", 8000)
            return

        numbered = [target_books[i] for i in values]
        self._push_undo("Number series", numbered)
        for i, new_value in values.items():
            target_books[i].apply_metadata({"series_index": new_value})
        self._refresh_rows_full(numbered)
        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel may be showing the Series # field

    # ------------------------------------------------------------------
    # Polish Book
    # ------------------------------------------------------------------

    def open_polish_book_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to polish)."
            )
            return

        dialog = PolishBookDialog(target_books, self)
        if dialog.exec() != PolishBookDialog.DialogCode.Accepted:
            return

        polished_in_place = dialog.result_polished_in_place()
        exported_paths = dialog.result_exported_paths()

        if polished_in_place:
            # Polishing rewrote these files directly on disk -- reload
            # each one fresh, in place in the list, same as Refresh List
            # and for the same reason: this isn't a staged edit, it's a
            # real file change. Undo entries may reference the
            # now-superseded book objects, so the stack is cleared too.
            fresh: dict[int, EpubBook] = {}

            def _reload_polished(old: EpubBook, _i: int) -> None:
                new = EpubBook(old.path)
                fresh[id(old)] = new
                # Calibre rewrote the file itself: if that changed a metadata
                # field, the History journal records it (old = the file before).
                if new.baseline is not None:
                    history.record(old.path, history.KIND_SAVE, old.baseline, new.baseline, note="Calibre Polish")

            run_with_progress(
                self, polished_in_place, _reload_polished,
                "Reloading…", threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False,
                label_for=lambda old: f"Loading: {os.path.basename(old.path)}",
            )
            self.books = [fresh.get(id(b), b) for b in self.books]
            self.undo_manager = UndoManager(max_entries=UNDO_MAX_ENTRIES)
            self.undo_act.setEnabled(False)
            self._rebuild_table()
            self._refresh_status()
            self._on_selection_changed()  # old selection referenced now-replaced book objects

        if exported_paths:
            self._load_paths(exported_paths)

        if polished_in_place or exported_paths:
            msg = f"Polished {len(polished_in_place)} book(s) in place"
            if polished_in_place:
                msg += " (the originals are in the Recycle Bin)"
            if exported_paths:
                msg += f", exported {len(exported_paths)} polished copy/copies"
            QMessageBox.information(self, "Polished", msg + ".")

    # ------------------------------------------------------------------
    # Tools > History (the operations journal, core/history.py)
    # ------------------------------------------------------------------

    def open_history_dialog(self) -> None:
        # Opt-in (off by default): nothing is recorded until the user turns it on.
        title = "History"
        if not history.history_enabled():
            if not history.journal_exists():
                answer = QMessageBox.question(
                    self, "History",
                    "History is off. Turn it on? From then on, metadata changes this program saves are "
                    "recorded here. Nothing has been recorded so far.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                app_settings.save_history_enabled(True)
            else:
                title = "History (recording is off)"
        restored: list[str] = []

        def _apply_restore(path: str, values: dict) -> str:
            # Runs on the dialog's worker thread: no widgets here, only the
            # file write and a note of the path for the refresh below.
            problem = history.apply_restore(path, values)
            if not problem:
                restored.append(path)
            return problem

        HistoryDialog(history.get_journal(), _apply_restore, self, title).exec()
        self._reload_restored(restored)

    def _reload_restored(self, paths: list[str]) -> None:
        """Re-reads every loaded book whose file a History restore rewrote,
        so its row shows what is on disk now. Unsaved edits on such a book
        are replaced by the file's restored values (the status bar says so)."""
        wanted = {os.path.normcase(os.path.abspath(p)) for p in paths}
        stale = [b for b in self.books if os.path.normcase(os.path.abspath(b.path)) in wanted]
        if not stale:
            return
        had_edits = sum(1 for b in stale if b.dirty and not b.stamp_only_dirty)
        fresh: dict[int, EpubBook] = {}
        run_with_progress(
            self, stale, lambda old, _i: fresh.__setitem__(id(old), EpubBook(old.path)),
            "Reloading…", threshold=LOAD_PROGRESS_THRESHOLD, cancellable=False,
            label_for=lambda old: f"Loading: {os.path.basename(old.path)}",
        )
        selected = self._currently_selected_books()
        self.books = [fresh.get(id(b), b) for b in self.books]
        # Undo entries may reference the replaced book objects (as after Polish).
        self.undo_manager = UndoManager(max_entries=UNDO_MAX_ENTRIES)
        self.undo_act.setEnabled(False)
        self.redo_act.setEnabled(False)
        self._rebuild_table()
        self._select_books([fresh.get(id(b), b) for b in selected])
        self._refresh_status()
        self._on_selection_changed()
        message = f"History: reloaded {len(stale)} restored book(s) from disk."
        if had_edits:
            message += f" {had_edits} of them had unsaved edits, now replaced by the restored file."
        self.status.showMessage(message, 10000)

    # ------------------------------------------------------------------
    # Send to Kobo (USB) / Send to eReader (Wireless)
    # ------------------------------------------------------------------

    def open_send_to_kobo_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to send)."
            )
            return
        dialog = SendToKoboDialog(target_books, self, save_books=self._save_books_before_sending)
        dialog.exec()
        if dialog.saved_any:
            self._rebuild_table()
            self._refresh_status()
            self._on_selection_changed()
            self._show_journal_notice()

    def _save_books_before_sending(self, books: list[EpubBook]) -> list[tuple[str, str]]:
        """Send to Kobo's "Save and Send": saves these books in place (as Save All does) and returns
        [(path, error)] for the ones that failed."""
        return self._save_books(books, output_folder=None)

    def open_send_to_ereader_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to send)."
            )
            return
        dialog = SendToEreaderDialog(target_books, self)
        dialog.exec()

    # ------------------------------------------------------------------
    # Open Library lookup
    # ------------------------------------------------------------------

    def open_open_library_dialog(self) -> None:
        self._open_library_flow()

    def open_open_library_local_dialog(self) -> None:
        """Metadata > Look Up > Open Library (Local Database)...: the same
        flow against the offline database. Without one set up, explain and
        offer Tools > Open Library Database... rather than just failing."""
        from core.openlibrary_local import OpenLibraryLocalError, open_database

        name = "Open Library (Local Database)"
        path = app_settings.load_open_library_database()
        if not path or not os.path.isfile(path):
            reply = QMessageBox.question(
                self, name,
                "No local Open Library database is set up yet. It's built from Open Library's free bulk "
                "dumps, which you download yourself.\n\nOpen Tools > Open Library Database... to set it up?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.open_open_library_settings_dialog()
            path = app_settings.load_open_library_database()
            if not path or not os.path.isfile(path):
                return
        try:
            open_database(path)  # fail here, with the file's own message, not once per book
        except OpenLibraryLocalError as exc:
            QMessageBox.warning(self, name, f"{exc}\n\nCheck Tools > Open Library Database...")
            return
        self._open_library_flow(local_path=path)

    def _open_library_flow(self, local_path: str = "") -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to look up)."
            )
            return

        dialog = (
            OpenLibraryDialog(target_books, self, local_path=local_path) if local_path
            else OpenLibraryDialog(target_books, self)
        )
        self._apply_lookup_dialog(dialog, target_books, "Open Library")

    def open_isfdb_dialog(self) -> None:
        """Metadata > Look Up > ISFDB (Local Database)...: the lookup against the offline ISFDB
        database. Without one set up, explain and offer Tools > ISFDB Database... rather than
        just failing."""
        from core.isfdb_local import IsfdbLocalError, open_database

        name = "ISFDB (Local Database)"
        path = app_settings.load_isfdb_database()
        if not path or not os.path.isfile(path):
            reply = QMessageBox.question(
                self, name,
                "No local ISFDB database is set up yet. It's built from ISFDB's free MySQL backup, which you "
                "download yourself.\n\nOpen Tools > ISFDB Database... to set it up?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.open_isfdb_settings_dialog()
            path = app_settings.load_isfdb_database()
            if not path or not os.path.isfile(path):
                return
        try:
            open_database(path)  # fail here, with the file's own message, not once per book
        except IsfdbLocalError as exc:
            QMessageBox.warning(self, name, f"{exc}\n\nCheck Tools > ISFDB Database...")
            return
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books", "Open some books first (or select the ones to look up)."
            )
            return
        self._apply_lookup_dialog(IsfdbDialog(target_books, self, local_path=path), target_books, "ISFDB")

    def _apply_lookup_dialog(self, dialog, target_books: list[EpubBook], source: str) -> None:
        """Runs a lookup dialog and applies what the user ticked: the per-field overwrite review,
        one undo step, the covers (if the dialog has any), then a confirmation."""
        if dialog.exec() != dialog.DialogCode.Accepted:
            return

        metadata_changes = dialog.accepted_metadata()  # row index -> {field_key: value}
        accepted_covers = getattr(dialog, "accepted_covers", None)
        cover_changes = accepted_covers() if accepted_covers else {}  # row index -> (image_bytes, mime)
        if not metadata_changes and not cover_changes:
            return

        # Per-field review before anything is actually applied -- covers
        # are a separate, visual thing (not reviewed field-by-field
        # here), only the text metadata goes through this. Skips itself
        # entirely if nothing found would overwrite an existing,
        # different value; see resolve_overwrite_conflicts()'s own
        # docstring. None means the user cancelled the review outright,
        # which aborts applying the cover changes too, not just metadata.
        if metadata_changes:
            metadata_changes = resolve_overwrite_conflicts(self, target_books, metadata_changes, _field_label)
            if metadata_changes is None:
                return
        if not metadata_changes and not cover_changes:
            return

        affected_rows = set(metadata_changes) | set(cover_changes)
        affected_books = [target_books[row] for row in affected_rows]
        self._push_undo(f"Import metadata from {source}", affected_books)
        for row, fields in metadata_changes.items():
            target_books[row].apply_metadata(fields)
        for row, (image_bytes, mime) in cover_changes.items():
            target_books[row].set_cover(image_bytes, mime)
        self._refresh_rows_full(affected_books)

        self._refresh_status()
        self._on_selection_changed()  # bulk-edit panel may be showing a field this just changed
        QMessageBox.information(
            self, "Applied",
            f"Applied {source} data to {len(affected_books)} book(s). Remember to save.",
        )

    # ------------------------------------------------------------------
    # Generate Cover from Metadata
    # ------------------------------------------------------------------

    def open_cover_generator_dialog(self) -> None:
        target_books = self._selection_or_all_books()
        if not target_books:
            QMessageBox.information(
                self, "No books",
                "Open some books first (or select the ones to generate covers for).",
            )
            return

        dialog = CoverGeneratorDialog(target_books, self)
        if dialog.exec() != CoverGeneratorDialog.DialogCode.Accepted:
            return

        covers = dialog.accepted_covers()  # book index -> (image_bytes, mime)
        if not covers:
            return

        affected_books = [dialog.books[i] for i in covers]
        self._push_undo("Generate cover from metadata", affected_books)
        for i, (image_bytes, mime) in covers.items():
            dialog.books[i].set_cover(image_bytes, mime)
        self._refresh_affected_rows(affected_books)

    # ------------------------------------------------------------------
    # File > Import and Convert (the "Import to EPUB" dialog)
    # ------------------------------------------------------------------

    def open_ebook_convert_dialog(self) -> None:
        dialog = EbookConvertDialog(self)
        if dialog.exec() != EbookConvertDialog.DialogCode.Accepted:
            return
        paths = dialog.converted_epub_paths()
        if paths:
            self._load_paths(paths)

    # ------------------------------------------------------------------
    # Settings: columns / genres / languages
    # ------------------------------------------------------------------

    def open_column_settings_dialog(self) -> None:
        """Add/Remove Columns -- redactor_common's field-key-based
        ColumnSettingsDialog (the same one cbz/mp3/video use)."""
        header = self.table.horizontalHeader()
        labels = {
            COLUMN_KEYS[i]: self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())
        }
        # The columns in the order the table SHOWS them (a header drag included), hidden ones at their place.
        columns = [(key, labels[key]) for key in visual_column_keys(header, COLUMN_KEYS)]
        hidden = {COLUMN_KEYS[i] for i in range(self.table.columnCount()) if self.table.isColumnHidden(i)}
        dialog = ColumnSettingsDialog(
            columns, hidden, protected_columns=frozenset({"filename"}), parent=self,
        )
        dialog.exec()
        new_hidden = dialog.hidden_fields()
        self.table.setUpdatesEnabled(False)  # one repaint at the end, no flicker
        try:
            for i, key in enumerate(COLUMN_KEYS):
                self.table.setColumnHidden(i, key in new_hidden)
            apply_column_order(header, dialog.column_order(), {key: i for i, key in enumerate(COLUMN_KEYS)})
        finally:
            self.table.setUpdatesEnabled(True)
        self._on_columns_changed()

    def open_genre_settings_dialog(self) -> None:
        def load_defaults_fn() -> list[tuple[str, str]]:
            return [(g, g) for g in app_settings.load_visible_default_genres()]

        def add_dialog_fn(parent_widget) -> None:
            text, ok = QInputDialog.getText(parent_widget, "Add Genre", "New genre name:")
            if ok and text.strip():
                app_settings.add_custom_genre(text.strip())

        def load_custom_fn() -> list[tuple[str, str]]:
            return [(g, g) for g in app_settings.load_custom_genres()]

        dialog = ManageListDialog(
            "Add/Remove Genres", load_defaults_fn, load_custom_fn,
            add_dialog_fn, app_settings.remove_custom_genre,
            app_settings.hide_default_genre, app_settings.restore_default_genres, self,
        )
        dialog.exec()

    def open_language_settings_dialog(self) -> None:
        def load_defaults_fn() -> list[tuple[str, str]]:
            return [(code, f"{name} ({code})") for code, name in app_settings.load_visible_default_languages()]

        def add_dialog_fn(parent_widget) -> None:
            code, ok = QInputDialog.getText(
                parent_widget, "Add Custom Language",
                "Language code (ISO 639-1, e.g. \"pt\" for Portuguese):",
            )
            if not ok or not code.strip():
                return
            name, ok = QInputDialog.getText(
                parent_widget, "Add Custom Language", "Display name (e.g. \"Portuguese\"):"
            )
            if not ok or not name.strip():
                return
            app_settings.add_custom_language(code.strip(), name.strip())

        def load_custom_fn() -> list[tuple[str, str]]:
            return [(code, f"{name} ({code})") for code, name in app_settings.load_custom_languages()]

        dialog = ManageListDialog(
            "Add/Remove Languages", load_defaults_fn, load_custom_fn,
            add_dialog_fn, app_settings.remove_custom_language,
            app_settings.hide_default_language, app_settings.restore_default_languages, self,
        )
        dialog.exec()

    # ------------------------------------------------------------------
    # About / Changelog
    # ------------------------------------------------------------------

    def open_about_dialog(self) -> None:
        icon_path = resource_path("assets", "icon.png")
        about_path = resource_path("ABOUT.md")
        AboutDialog(
            app_name=APP_NAME,
            app_version=APP_VERSION,
            release_label=RELEASE_LABEL,
            icon_path=icon_path,
            about_path=about_path,
            component_versions={"redactor_common": REDACTOR_COMMON_VERSION},
            repo_url=APP_REPO_URL,
            component_repo_urls={"redactor_common": REDACTOR_COMMON_REPO_URL},
            parent=self,
        ).exec()

    def open_changelog_dialog(self) -> None:
        changelog_path = resource_path("CHANGELOG.md")
        ChangelogDialog(changelog_path, self).exec()

    def open_credits_dialog(self) -> None:
        credits_path = resource_path("CREDITS.md")
        CreditsDialog(credits_path, self).exec()

    # ------------------------------------------------------------------
    # Performance logging (see core/perf_log.py)
    # ------------------------------------------------------------------

    def toggle_perf_logging(self) -> None:
        enabled = self.perf_logging_act.isChecked()
        perf_log.set_enabled(enabled)
        app_settings.save_perf_logging_enabled(enabled)
        if enabled:
            QMessageBox.information(
                self, "Performance Logging Enabled",
                "Timing details for table rebuilds and saves will be appended to:\n\n"
                f"{perf_log.log_path()}\n\n"
                "Do the slow operation again now. Then use Tools > Open "
                "Performance Log… to find the file.",
            )

    def open_perf_log_file(self) -> None:
        path = perf_log.log_path()
        if not os.path.isfile(path):
            QMessageBox.information(
                self, "No Log Yet",
                "There is no performance log yet. Tick Tools > Enable Performance "
                "Logging first, then do the slow operation again.",
            )
            return
        reveal_in_file_manager(path)

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------

    def _apply_filter(self, text: str) -> None:
        text = text.strip().lower()
        for row in range(self.table.rowCount()):
            book = self._book_for_row(row)
            if book is None:
                continue
            if not text:
                self.table.setRowHidden(row, False)
                continue
            haystack = f"{os.path.basename(book.path)} {book.metadata.title}".lower()
            self.table.setRowHidden(row, text not in haystack)
        self._schedule_icon_visibility_check()  # filtering changes which rows are actually visible

    def _count_dirty(self) -> int:
        return sum(1 for b in self.books if b.dirty)

    def _refresh_status(self) -> None:
        dirty = self._count_dirty()
        errors = sum(1 for b in self.books if b.load_error)
        msg = f"{len(self.books)} book(s) loaded"
        if dirty:
            msg += f"  \u2022  {dirty} unsaved change(s)"
        if errors:
            msg += f"  \u2022  {errors} failed to load"
        self.status_label.setText(msg)

    def _has_unsaved_changes(self) -> bool:
        """For the "discard unsaved changes?" checks: a typed, not yet
        Applied panel edit is applied first (undoable), so it counts and is
        asked about instead of vanishing with the list; answering No keeps it."""
        self._commit_pending_panel_edits()
        return self._count_dirty() > 0

    def _confirm_discard(self, action_desc: str) -> bool:
        reply = QMessageBox.question(
            self,
            "Unsaved changes",
            f"You have unsaved changes. If you continue, they are lost.\n\nDo you want to {action_desc}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def closeEvent(self, event) -> None:
        if self._has_unsaved_changes() and not self._confirm_discard("quit without saving"):
            event.ignore()
            return
        # Remember exactly what's loaded right now (including an empty
        # list, if nothing is) so the next launch can pick back up where
        # this session left off -- see _restore_last_session().
        app_settings.save_last_session_files([b.path for b in self.books])
        event.accept()
