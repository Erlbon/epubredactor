"""Shared test setup: isolate Calibre/Sigil lookup from whatever is
actually installed on the machine running the tests. Their well-known
install-folder tier would otherwise find a real install under Program
Files and break tests that simulate it being absent."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_install_dirs(monkeypatch):
    import core.calibre_tools as calibre_tools
    import core.sigil_tools as sigil_tools

    monkeypatch.setattr(calibre_tools, "_default_install_dirs", lambda: [])
    monkeypatch.setattr(sigil_tools, "_default_install_dirs", lambda: [])


@pytest.fixture(autouse=True)
def _isolated_save_log(monkeypatch, tmp_path):
    """With History on, Save All appends one line to save_log.txt next to the crash log (the project folder when
    running from source): tests point the crash log at a temporary folder so no test writes there."""
    from core import crash_log

    monkeypatch.setattr(crash_log, "log_path", lambda: str(tmp_path / "logs" / "epubredactor_crash.log"))


@pytest.fixture(autouse=True)
def _no_windows_left_behind():
    """Deletes every window a test left open, on the GUI thread, before the next test starts. Tests create a
    MainWindow() and drop it; it used to live on until the garbage collector got to it, and meanwhile its timers ran
    in later tests (a never-shown window restored a session into the next test's fake books 2 s on, and PyQt aborted
    the run on the TypeError: the Linux release build, 2026-10-18 to 2026-11-19). deleteLater, not close(): a close
    would run closeEvent (save prompts, session saving) after the test's own patches are gone."""
    yield
    from PyQt6.QtCore import QCoreApplication, QEvent
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    # As the app does at quit: a window deleted while its covers still decode on the pool could deadlock the run.
    from redactor_common.gui.async_icon_cache import drain_cache_pool

    drain_cache_pool()
    for widget in app.topLevelWidgets():
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _non_blocking_message_boxes(monkeypatch):
    """QMessageBox.information/warning/critical are modal and never
    return under the offscreen test platform -- two tests
    (test_main_window_overwrite.py, test_perf_logging_wiring.py) hung
    forever on a plain "Done"/"Enabled" notice. Stub the notice-style
    ones; question() is left alone since its answer drives logic and
    tests patch it explicitly where needed. A test can still patch any
    of these itself to assert on them."""
    from PyQt6.QtWidgets import QMessageBox

    ok = QMessageBox.StandardButton.Ok
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *args, **kwargs: ok))


@pytest.fixture(autouse=True)
def _isolated_update_settings(monkeypatch, tmp_path):
    """Help > Check for Updates keeps its switch in epubredactor_updates.json next to the settings; tests use a
    temporary one, so the daily check is off in every test and nothing is written to the project folder."""
    from core import app_paths
    monkeypatch.setattr(app_paths, "updates_json_path", lambda: str(tmp_path / "epubredactor_updates.json"))


@pytest.fixture(autouse=True)
def _isolated_settings_and_perf_flag(monkeypatch, tmp_path):
    """Keep tests off the real dev-mode epubredactor_settings.ini (a
    test toggling perf logging used to persist that into the
    developer's own settings) and reset perf logging's in-process flag,
    which otherwise leaks from one test into the next."""
    import core.perf_log as perf_log
    import gui.app_settings as app_settings

    monkeypatch.setattr(app_settings, "_settings_ini_path", lambda: str(tmp_path / "settings.ini"))
    monkeypatch.setattr(perf_log, "_enabled", False)


@pytest.fixture(autouse=True)
def _isolated_history_journal(monkeypatch, tmp_path, tmp_path_factory):
    """The History journal (core/history.py) lives next to the settings and
    is switched on by a key in them: tests read the test settings ini (as
    gui/app_settings does above, so history is OFF unless a test turns it
    on) and get a journal in a folder of their own, outside tmp_path so
    tests that list tmp_path never see it."""
    from core import history
    from redactor_common.core.journal import Journal

    monkeypatch.setattr(history, "_settings_ini_path", lambda: str(tmp_path / "settings.ini"))
    folder = tmp_path_factory.mktemp("journal")
    history.set_journal(Journal(str(folder / "history_journal.jsonl")))
    yield
    history.set_journal(None)


@pytest.fixture(autouse=True)
def _isolated_rename_log(monkeypatch, tmp_path):
    """File > Undo Last Rename's log (redactor_common's RenameLog) lives
    next to the settings -- the project folder when running from source.
    Tests that rename files point it at a temporary folder instead, built
    by the app's own factory (so the History journal hook is on it)."""
    import gui.main_window as main_window

    log = main_window._make_rename_log(str(tmp_path / "rename_log.json"))
    monkeypatch.setattr(main_window, "_rename_log", lambda: log)
