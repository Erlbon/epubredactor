# Developing the EPUB Redactor

This page is for people who change or build the EPUB Redactor. The [README](../README.md) is for users.

Contents:

- [Run from source](#run-from-source)
- [Run the tests](#run-the-tests)
- [Build the Windows .exe](#build-the-windows-exe)
- [Release and version](#release-and-version)
- [How the program edits metadata](#how-the-program-edits-metadata)
- Notes on parts of the program:
  [validation](#notes-on-validation),
  [filename and content tools](#notes-on-the-filename-and-content-tools),
  [Detect Missing Spaces](#notes-on-detect-missing-spaces),
  [running headers](#notes-on-running-headers),
  [Author Sort](#notes-on-author-sort),
  [series, collection and date](#notes-on-series-collection-and-date),
  [the turned E](#notes-on-the-turned-e),
  [online lookups](#notes-on-google-books-and-open-library-lookups),
  [Open Library database](#notes-on-the-local-open-library-database),
  [ISFDB database](#notes-on-the-local-isfdb-database),
  [covers](#notes-on-covers),
  [menu bar](#notes-on-the-menu-bar),
  [Calibre](#notes-on-the-calibre-lookup),
  [Sigil](#notes-on-open-in-sigil),
  [Polish Book](#notes-on-polish-book),
  [Kobo](#notes-on-send-to-kobo-usb),
  [eReader](#notes-on-send-to-ereader-wireless),
  [Rebuild Manifest](#notes-on-rebuild-manifest),
  [saving, Undo and History](#notes-on-saving-undo-and-history),
  [settings](#notes-on-settings),
  [crash log](#notes-on-the-crash-log),
  [renaming one file](#notes-on-renaming-one-file),
  [the table](#notes-on-the-table),
  [opening files](#notes-on-opening-files)
- [Project layout](#project-layout)
- [Possible extensions](#possible-extensions)

## Run from source

The program runs on any system with Python and PyQt6.

```
python ../redactor-build-tools/devenv/venv_sync.py .   # this repo's own .venv at the redactor_common pin (never pip
                                                       # install -r requirements.txt into the shared Python)
.venv\Scripts\python main.py                           # .venv/bin/python on Linux/macOS
```

The shared interface and core code is in [redactor_common](https://github.com/Erlbon/redactor_common).
`requirements.txt` pins it to one tag.

## Run the tests

```
.venv\Scripts\python -m pytest                         # .venv/bin/python on Linux/macOS
```

The whole suite runs before every push (the hook is in `.githooks/`). GitHub runs it on Windows and Linux
(`.github/workflows/tests.yml`). On a computer with no display, set `QT_QPA_PLATFORM=offscreen` first.

## Build the Windows .exe

Do this **on a Windows computer**: PyInstaller builds for the system it runs on.

1. Install Python 3.10 or later from python.org. Tick "Add to PATH" during the installation.
2. Copy this whole folder to the Windows computer. Include `assets/`, which holds the program icon.
3. Put [redactor-build-tools](https://github.com/Erlbon/redactor-build-tools) in the folder next to it.
4. Double-click `build_exe.bat`, or run it from a command prompt. It makes or refreshes this repo's own `.venv`
   (`venv_sync.py`) and builds with it.
5. Find the finished program at `dist\epubredactor.exe`. It carries the icon, needs no Python, and runs from
   anywhere.

`build_exe.bat` also makes the installer, `dist\epubredactor-setup.exe`. That step needs Inno Setup 6.

**If the taskbar or title bar shows the plain Python icon and not the turned E:**

- **With `python main.py`:** Windows groups the taskbar by the identity of `python.exe`, unless the process has its own
  AppUserModelID. `main.py` sets that ID on Windows. If you have an old copy, get the newest `main.py`.
- **With the built `.exe`:** Windows keeps old taskbar icons in a cache. Delete `dist\epubredactor.exe` and build
  again, or sign out and in, or restart `explorer.exe`.

The `.exe` is not signed, so Windows SmartScreen warns about an "unrecognized app" the first time. Click "More info",
then "Run anyway".

## Release and version

- `bump_version.py` writes the build number (`YYYY-MM-DD#NN`) to `core/version.py`.
- `python -m redactor_common.release publish` makes the Windows release. Its settings are in `pyproject.toml`.
- `.github/workflows/release.yml` builds the Linux file and adds it when the release is published.

## How the program edits metadata

An EPUB is a zip file. It contains an OPF ("package") XML document with the book's metadata. The program does this:

1. It opens the zip and finds the OPF through `META-INF/container.xml`.
2. It reads these parts of the OPF:
   - `<dc:title>`, `<dc:publisher>`, `<dc:language>`, `<dc:description>`, `<dc:date>` and `<dc:subject>`
   - `<dc:creator>`, with `opf:file-as` for Author Sort
   - the series `<meta>` tags
   - the ISBN `<dc:identifier>`, kept separate from the book's primary (unique) identifier
   - the DDC classification, a `<dc:subject opf:authority="DDC">`, kept separate from ordinary genre subjects
   - the cover image, found by the EPUB3 `properties="cover-image"` manifest attribute or the EPUB2
     `<meta name="cover">` convention.
3. On save, it writes a **new** zip with a new OPF, and with the cover file if you changed it. It copies every other
   file byte for byte. It keeps `mimetype` as the first, uncompressed entry, as the EPUB specification demands.

A cover that you did not touch is copied byte for byte too. Metadata edits touch nothing else in the book (text,
styles). Some repairs do change other files: running headers, table of contents, image compression, orphaned files.

## Notes on validation

This is not a full EPUB or accessibility validator. [epubcheck](https://github.com/w3c/epubcheck) does that, and this
program does not try to do it again. It also does not borrow code from Sigil. Sigil's validation is GPLv3 C++, tied
closely to its own program and hard to move.

The checks cover the structural problems that matter most when you edit metadata in bulk. These problems can stop a
book from opening, lose its cover or contents, or block a metadata edit without a message. The program does **not**
check that each chapter's XHTML is well formed, so that large batches load fast.

What is checked:

- the `mimetype` entry (every save corrects it, whatever the source had)
- that the primary identifier points at something real
- that title and language are present
- manifest entries whose files are missing
- duplicate manifest ids
- spine entries that point at nothing
- a missing table of contents
- DRM (found only: this program never removes DRM or works around it).

There are four statuses:

- **OK**: no issues.
- **ISSUES**: warnings only.
- **DRM**: protected, but otherwise a valid EPUB.
- **INVALID**: broken, or not reliable to open. A book with DRM and a real structural problem shows INVALID, because
  that is the larger problem.

After a save in place, validation runs again on the file on disk. So the Status column shows what is really there.

## Notes on the filename and content tools

Parse Filename and Scan File Content both make a best guess that you review before you apply it. Real filenames and
front matter vary too much for a reliable parser.

**Two adjacent fields.** Parsing is ambiguous when only a space separates two pattern fields and the first value also
contains spaces. An example is a series name of several words before a number. Fields that hold numbers (series number,
date parts, DDC, ISBN) match digits only, which solves that common case. No rule solves every case.

**Spaces.** A space in the pattern matches any run of spaces in the filename, so an extra space does no harm. A
*missing* space still does not match. To allow it would bring back the ambiguity between fields.

**Leading zeros.** A parsed Series # loses its leading zeros ("03" becomes "3", "03.5" becomes "3.5"). Filenames often
have them only for the sort order.

**Which part is scanned.** Scan File Content reads the first and last few documents in reading order (title page,
copyright page, colophon). It stops when it has read enough text, so a large batch stays fast.

**The starting pattern.** Parse Filename tries every pattern in your history on the loaded filenames, and some built-in
templates too. It starts with the one that matches the most. The last pattern you used can belong to a different batch.
On a tie, the more recent pattern wins. If nothing matches, it uses the last pattern.

## Notes on Detect Missing Spaces

The check looks for a period, comma, semicolon, colon, `!` or `?` with a letter directly after it. This almost never
gives a wrong hit: a space or a digit follows the mark in abbreviations and decimals.

A wider rule would look for a lower-case letter directly before an upper-case one, as in `TheGreatGatsby`. It would find
more real problems. But it would also flag names such as McDonald, DiCaprio, MacArthur and LeBron, so it is left out.
For the same reason the check covers only Title and Series. Nothing is applied without a review.

## Notes on running headers

`core/page_headers.py` looks for evidence, not only for a pattern:

- a heading that repeats, and page numbers that rise through the whole book
- the title page is kept as front matter
- a chapter title in Title Case is not taken for a running header in capitals
- a heading with an OCR error ("RINO", "BANDITS1") is still found when its number fits the sequence.

A book without that evidence is not listed. The text is edited paragraph by paragraph and never serialised again, so
the rest of each document stays the same, byte for byte.

In the window, the change is written by an ordinary save, which keeps no copy of the old file. The Redact step
(`remove_page_headers`) and the `headers --fix` command use the Redact engine, which sends the original to the Recycle
Bin. The Redact step applies a book with twenty or more headers. One with fewer goes to Needs review.

## Notes on Author Sort

`opf:file-as` is an attribute on `<dc:creator>`. It is **not** out of date. It is still the most compatible way to
record a sort name, and it is what Calibre writes. EPUB3 has its own form, `<meta refines="..." property="file-as">`.
`opf:file-as` stays valid in EPUB3 for backward compatibility, so this program uses it. The series fields follow
the same rule: as compatible as possible.

Sort names match authors by position. If you set a sort name only for the first of several authors, only that one is
written. The others get no `file-as` at all, not a wrong guess.

The guess buttons split on the last space of a name (Author(s) to Author Sort) or on the first comma (the reverse).

## Notes on series, collection and date

- **Series** is written in **both** forms: Calibre's (`calibre:series`, `calibre:series_index`) and the EPUB3
  `belongs-to-collection` metadata. So a Kobo or Calibre of any version can read it.
- **Collection** is a separate `belongs-to-collection` entry with `collection-type="set"`. It is independent of the
  series entry (`collection-type="series"`). Calibre has no second form for it, so it is written once.
- **Date**: Year, Month and Day are one `<dc:date>`, only as precise as the values you give. A book with only a year does
  not get a false `-01-01`.
- **ISBN** is its own `dc:identifier`, separate from the book's primary identifier. The checksum check covers ISBN-10
  and ISBN-13. The field in the window accepts any text.

## Notes on the turned E

Unicode has no capital E turned by 180° as a character of its own. It has two near ones:

- Ǝ (U+018E, "LATIN CAPITAL LETTER REVERSED E"), which is a left-right *mirror*, not a rotation
- ǝ (U+01DD, lower case), which really is a 180° turn.

A window title can show only Unicode text; it cannot rotate a letter. So the program name uses Ǝ, the usual choice.
The program **icon** is an image, and it uses an E that is really turned by 180°.

## Notes on Google Books and Open Library lookups

- Both need an internet connection. If one fails, the dialog says so and offers Search Again.
- A free search has a limit. After many searches a service can answer HTTP 429. The program waits a short time and
  tries again before it reports an error. The limit usually clears within a few seconds.
- The search uses title and author text, so a match is probable, not certain. Nothing is written until you review it
  and click Apply.
- One checkbox per book decides if that book's result is used at all.
- **Overwrite review.** A second dialog opens if Apply would replace a value that is different and not blank. It lists
  every affected field with the current value beside the new one, each with a checkbox. A blank field starts ticked. A
  real overwrite starts UNTICKED, so you choose each one. A batch that overwrites nothing skips this review.
- Covers are not part of the field review. You compare them by eye on the thumbnail.
- Look Up > Calibre uses the same review. The review came from the sister program cbzredactor.
- Neither service needs an API key at the level this program uses them.
- The online Open Library lookup does not import Language. Open Library uses 3-letter codes and this program uses
  2-letter ISO 639-1 codes. See `core/open_library_lookup.py`.

## Notes on the local Open Library database

Tools > Open Library Database builds an offline lookup database from Open Library's bulk dumps: the editions, and the
authors for their names. You download the dumps; the program never does. Two features then use the database before any
online source: Metadata > Look Up > Open Library (Local Database), and the Redact step "Fill empty fields from lookups
(local database first)". Only editions with a valid ISBN are kept, in the languages you choose.

**Measured on real samples:** the first 25,000 editions and 104,000 authors of the 2026-08-31 dumps. The files are
sorted by key, so their start does not represent the whole.

- Every line had the 5 columns.
- A kept edition takes about 292 to 296 bytes.
- `languages` are MARC-style 3-letter keys (`eng`, `ger`, `fre`, `nor`, also `cmn`, `mul`, `und`).
- `covers` is a list of integer ids. Some are `-1`, which is ignored.
- `authors` is `[{"key": ...}]`. An author can be missing from the authors dump. The edition then keeps the key but has
  no name.
- Publish dates are almost always "March 14, 2001", "April 1998", "1997" or ISO.

**Works dump (optional).** Many editions list no author while their work does. Give the works dump, or the all-types
dump, as a third source. Editions with no author then take the author of their work. The work's `authors` are
`[{"author": {"key": ...}, "type": {...}}]`, checked against one live work record. This is an extra pass before the
editions pass. It keeps the work-to-author keys in a temporary table on disk. ESTIMATE (no works dump has been read):
about 10 to 15 more minutes, and about 1 GB more temporary disk.

**Covers.** A local match records Open Library's cover id. Find Better Covers and the Redact cover step fetch
`covers.openlibrary.org/b/id/<id>-L.jpg` directly for it. The size limit and image checks are the same as for a cover
by ISBN, but Open Library's limit on ISBN lookups per computer does not apply. The local lookup dialog shows that cover
beside the current one, and Apply sets it as the online lookup does. Nothing is fetched unless you run one of these.
Ids of 0 or less are skipped.

**Not yet verified:**

- the full dumps: size, speed and memory at 10^7 scale
- the spread of languages and ISBNs beyond the start of the file
- how many editions lack an author but have one on their work.

## Notes on the local ISFDB database

Tools > ISFDB Database builds an offline lookup database from the ISFDB's MySQL backup
(`backup-MySQL-55-YYYY-MM-DD.zip`, from isfdb.org/wiki/index.php/ISFDB_Downloads). You download it; the program never
does. Metadata > Look Up > ISFDB (Local Database) and the Redact step "Fill empty fields from lookups" use it before
Open Library.

It exists for the **series and series number**. The ISFDB's own web API finds a book only by ISBN, external ID or
publication number, and returns no series. So a local copy is the only way to get them.

**Measured on the real backup of 2025-12-27** (1.5 GB of SQL, 68 tables; the text is UTF-8 although the tables declare
latin1):

- The build reads nine tables (8.4 million rows) in about 70 s. The whole build took 104 s here.
- The database is 154 MB, with 425,406 books. 211,123 of them are in a series. 97,755 are variant or translated titles
  that take the series of their parent.
- It has 638,577 editions with a valid ISBN (116,684 of them e-books), out of 921,821 publications.
- Lookups take milliseconds (15 lookups: 0.13 s).

A title is the abstract book, and a publication is one printing of it:

- `works` has title, authors, year of first publication, series, number and language.
- `editions` has ISBN, publisher, date, binding and pages.

The build never reads the account tables of the dump (`mw_user`, `emails`, `web_api_users`).

**Matching:**

- An exact ISBN is trusted (95%), like any ISBN match. A title and author match is a guess (60%) and goes to Needs review.
- A title match fills the ISBN only when that is safe. It takes an ISFDB e-book edition of the book, the closest in
  year. If there is none, it takes a print edition from the very year the book already says. If editions from different
  publishers are equally close, it takes none.
- The ISFDB adds "(Author)" to a series name to tell series apart. The program removes it: "Voyagers (Ben Bova)" becomes
  "Voyagers".
- A series number is taken only with its series, or for a book that already has that very series.
- Numbers such as 2.5 come from the ISFDB's own sub-numbers.
- A series name with alternatives ("Neuromancer / Sprawl Trilogy") is taken as it is.

The ISFDB's data has a Creative Commons Attribution licence. It is credited in CREDITS.md (Help > Credits).

## Notes on covers

**Generate Cover from Metadata:**

- It works offline: no network request and no lookup. It draws a plain background with title, author and series, using
  Qt's own QPainter and QImage. So the program needs no extra image library such as Pillow.
- The background colour comes from a hash of the title, not from chance. The same title always gives the same colour,
  and different books in a batch get different colours.
- A book with no title gets the text "(Untitled)". The cover is never blank, and the text shows that the title is
  missing.

**Junk covers.** The flag is not part of the book. It is not written to the EPUB, does not mark the book as changed, and
is not in Undo. It is a note about a cover image, kept between sessions like a column width. A new cover loses the flag
because it is a different image.

**Cover size column.** Only the image header is read, so the column fills at once.

## Notes on the menu bar

The menus follow the shared layout of the Redactor family (the standard menus and labels of redactor_common). The same
command is in the same place, with the same key, in every program. The full list for users is in the
[README](../README.md#menus-and-shortcuts).

- No shortcut uses Ctrl+Alt. On Norwegian and other European keyboards, AltGr is Ctrl+Alt. Such a shortcut would fire
  when a user types @ or {.
- F1 is left free for help.
- When a command can do nothing, the status bar says why.
- The menu, the toolbar and the right-click menu share the same `QAction` objects, so they stay in step.

## Notes on the Calibre lookup

- Calibre must be installed. The program does not include it.
- The program does **not** load or run Calibre plugins itself. It starts Calibre's `fetch-ebook-metadata` as a separate
  process and reads the OPF that it prints. There are three reasons:
  - A plugin is Python code from someone else. To run it inside this program would be a security risk.
  - Calibre is GPLv3. To start its command-line tool, and not import its code, avoids licence questions.
  - Calibre's plugin interface is internal and changes between versions. Its command line is stable and documented.
- Your own Calibre settings decide which sources are used. Calibre's *default* sources are Google, Google Images,
  Amazon.com, Edelweiss and Open Library. Goodreads and FantasticFiction are **not** included (Goodreads closed its
  public API in 2020). To use them, first install the community plugin in Calibre (Preferences → Plugins).
- One lookup can take up to Calibre's own time limit (about 30 seconds), because it can ask several sources. So the
  dialog warns you before it starts on more than a few books.
- Nothing is written until you check the results and click Apply.
- Calibre's tools are console programs. Without a guard, Windows opens a console window for each one. It can take the
  focus and block this program's own dialog until you close it. All three Calibre features prevent that:
  see `core.calibre_tools.no_console_window_kwargs()`.
- When a search finds nothing, Calibre can print hundreds of lines. The program shortens them before it shows an error.
  Every batch does the same for its errors: see `summarize_errors()` in redactor_common's `core/error_summary.py`.
- If Calibre is not found, each dialog that needs it has two buttons. "Change Calibre Location…" is for a Calibre in an
  unusual place. "Download Calibre…" opens the official download page. Calibre is free.

## Notes on Open in Sigil

[Sigil](https://sigil-ebook.com) is a free, open-source (GPLv3) EPUB editor. It edits the raw markup of the EPUB, so it
can fix problems that this program does not. As with Calibre, it runs as a separate process and is never linked or
embedded: see [the Calibre notes](#notes-on-the-calibre-lookup) for the reasons.

If Sigil is not found, you can point to an installed copy or download it. A book with unsaved changes gives a warning but
is not blocked. Sigil edits the file on disk, so the program that saves last wins.

## Notes on Polish Book

- It needs Calibre. The metadata lookup, Import and Convert and Polish Book share one setting for the Calibre folder.
- Polishing is not a staged edit in memory: Calibre's `ebook-polish` works on the file on disk. On a book with unsaved
  changes, it would ignore those changes, and the reload afterwards would lose them. So such books are skipped, with a
  note.
- "Polish files in place" writes a temporary file next to the original and checks it. Then it swaps the file in
  (redactor_common's `commit_in_place`), and the original goes to the Recycle Bin. An interrupted or failed polish cannot
  damage the original.
- The book is then read again from disk. This clears the Undo list, because its entries no longer match the file.
- `ebook-polish` also has `--cover` and `--opf` options. They are not offered, because this program's own metadata code
  does both with more precision.

## Notes on Send to Kobo (USB)

- The program finds a Kobo by its `.kobo` folder, which every Kobo creates. Calibre uses the same method. On Windows it
  checks the root of each drive letter. On Linux and macOS it checks the usual places for removable drives.
- Files go to the root of the drive. A Kobo looks through its whole file system for books, so no special folder is needed.
- The copy has a `.part` name until it is complete, so a cable pulled out never leaves half a book.
- If a file with the same name is on the Kobo, the "Replace a book with the same file name already on the Kobo" box
  decides. Ticked (the default), the file is replaced. Unticked, the book is skipped. There is never a `Book (2).epub`.

## Notes on Send to eReader (Wireless)

- It uses [send2ereader](https://github.com/daniel-j/send2ereader) (MIT licence; you can host it yourself). The
  e-reader's browser shows a short key. A browser elsewhere uploads a file with that key. `send.djazz.se` and
  `bookdrop.cc` are in the list from the start. **Add…** adds another server.
- The upload is not automatic. send2ereader has no documented API: no README or specification for the upload address or
  the key exchange (its issue tracker was checked before this was built). A guess could fail without a clear message.
- So the program opens the server page in the browser and the book's folder in the file manager. The user types the key
  and drags the file in.

## Notes on Rebuild Manifest

- It fixes the validation error "file referenced in manifest is missing from archive". The book's internal list names a
  file (usually an image, a stylesheet or a chapter) that is not in the archive.
- It is a separate action, not a one-click fix. The other fixes change only structure, such as a missing language tag.
  This one can change the reading order, if the missing file was a spine document. It lists every missing file of every
  book first, and acts only on what you confirm.
- The file is already gone, so the repair loses nothing more. It removes the broken entry, and its place in the reading
  order if it had one. Reading programs that handle such an entry badly then work better.
- It cannot bring the missing file back. If you have the original file, add it again yourself.

## Notes on saving, Undo and History

- **Save** writes a temporary file, reads it back and then replaces the book (`EpubBook.save`). A crash in the middle
  cannot damage the original. No copy of the old file is kept.
- **Redact** and **Polish Book** use `commit_in_place`: the original goes to the Recycle Bin. If the Recycle Bin refuses
  it (a network or removable drive), the original stays beside the book as `<name>.redact-orig.epub`.
- **A book that failed to save** is marked **SAVE FAILED**, and Save All skips it afterwards. Some causes, such as a
  path that is too long, do not go away by themselves.
- **Undo** covers edits in memory, up to 50 steps. It does not cover file operations (Save, renames) or structural
  repairs. Those have their own review dialog, and an "undo" would have to change files on disk again.
- **History** is a journal, `epubredactor_journal.jsonl`, next to the settings file. It keeps the newest 50,000 changes,
  for up to 90 days. A field longer than 20,000 characters is noted but cannot be restored. A problem with the journal
  never stops a save; the status bar says so once.
- History records Save All, the command line, Redact, a metadata change made by Polish Book, and Restore itself.

## Notes on settings

Everything the program remembers is in one plain file, `epubredactor_settings.ini`. That includes the pattern history,
your own genres and languages, the last folder, the last list of books, column widths, the Calibre folder and the eReader
servers. The file is next to the program on Windows, in `~/.config/epubredactor` on Linux, and in the project folder when
you run from source.

The program does not use the Windows Registry. Settings there did not reliably survive an upgrade. A plain file is also
easier to back up, copy to a new computer or read.

## Notes on the crash log

- An error that the program does not handle writes a full traceback, with the time, to `epubredactor_crash.log`. The file
  is next to the settings file.
- New entries are added at the end, so you can see a pattern across crashes. The size of the file is limited.
- Where possible, the program also shows a message that names the log file.
- Python's `faulthandler` is switched on where possible. It can record a short trace of a native crash, for example
  inside Qt, which no Python exception handler can see.
- When you report a crash, this file helps the most.

One real bug was found this way. A book had a damaged cover image: the compressed data was bad, but the zip structure was
not. It stopped the whole batch from loading, not only that one book. Other kinds of damage were already caught; this
kind was not.

## Notes on renaming one file

- This is not Rename / Export / Move. That tool builds names from metadata, for a whole batch. This one takes an exact
  name for one file, to correct a typing error.
- It acts on disk as soon as you confirm. Undo does not cover it, but File > Undo Last Rename does.
- The extension always stays as it was, whatever you type.
- The program refuses a name that is not valid on Windows: illegal characters, a reserved name such as `CON`, too
  long, or a space or dot at the end. It also refuses a name that another file in the folder has. It says why and changes
  nothing. It does not add a number, as the batch tool does: you get exactly the name you typed, or a clear error.

## Notes on the table

Click a column header to sort, and click again to reverse. Drag a header to move the column. Every row holds a direct
reference to its book, not a row number. So sorting, moving, filtering and bulk edits always match the right book.

Column **widths** are fitted to the content once: the first time you load books with nothing saved. After that, the
widths you set are kept, also after a restart. Column **visibility** and **order** are kept in the same way.

Colours for the selected row and the current cell do not depend on the theme, so the row colours for unsaved changes and
status do not hide them.

For a large list (500 or more books), each rebuild of the table shows its own progress. Without it, the window can look
frozen.

## Notes on opening files

- The folder picker is Qt's own, because the one in Windows cannot select several folders.
- Open Folder replaces the list. Open Files and drag-and-drop add to it.
- The program's own leftovers in a folder are never listed as books. Examples are a Redact backup
  (`Dune.redact-orig.epub`) and a hidden working copy.
- PDF is not offered in Import and Convert. A PDF has no real text flow, so the result is good for some files and bad for
  others.

## Project layout

```
main.py                                - entry point
core/epub_metadata.py                  - the metadata read/write engine, validation + fixes (no GUI code)
core/validation_issue.py               - validation issue/status data types
core/fields.py                         - shared list of editable fields
core/rename_pattern.py                 - "Tag to Filename" pattern engine (no GUI code)
core/author_sort.py                    - Author(s) <-> Author Sort naive guess conversions, both directions
core/filename_parser.py                - "Filename to Tag" parser, the reverse (no GUI code)
core/content_scan.py                   - heuristic metadata extraction from book content
core/language_detect.py                - stopword-based en/no/it/de/fr language guess
core/genres.py                         - common genre list + quick-pick merge logic
core/languages.py                      - default language list for the quick-pick menu
core/isbn.py                           - ISBN-10/13 validation, normalization, conversion
core/google_books_lookup.py            - Google Books metadata + cover lookup, network call injectable for testing
core/calibre_tools.py                  - shared Calibre install-folder/tool-path discovery, console-window suppression
core/sigil_tools.py                    - Sigil detection + launch (Open in Sigil)
core/calibre_lookup.py                 - Calibre fetch-ebook-metadata integration, subprocess call injectable for testing
core/ebook_convert.py                  - Calibre ebook-convert integration (Import and Convert)
core/ebook_polish.py                   - Calibre ebook-polish integration (Polish Book)
core/kobo_usb.py                       - USB Kobo detection + file copy (Send to Kobo)
core/app_paths.py                      - where this app's persistent files live (settings, crash log)
core/crash_log.py                      - global crash logging + faulthandler for native-level crashes
core/toc_generate.py                   - heading-based table-of-contents generation (Generate Table of Contents)
core/missing_space.py                  - punctuation-adjacent-to-letter detection (Detect Missing Spaces)
core/page_headers.py                   - running headers / page numbers left by a scan: detection with evidence, removal, rejoined sentences (Remove Running Headers and Page Numbers)
core/open_library_lookup.py            - Open Library metadata + cover lookup, network call injectable for testing
core/isfdb_import.py                   - builds the offline ISFDB lookup database from its MySQL backup (Tools > ISFDB Database)
core/isfdb_local.py                    - queries over that database: by ISBN, by title/author, with series and number
core/cover_generator.py                - placeholder-cover color/text decision logic (Generate Cover from Metadata)
core/version.py                        - app name + version string
core/author_clean.py                   - the fixes of Clean Up Authors
core/better_cover.py                   - Find Better Covers: a larger cover by ISBN from Open Library
core/conversion_safety.py              - the conversion policy: what happens to an original after Import and Convert
core/description_html.py               - HTML description to plain text
core/epub_duplicates.py                - the groups that Find Duplicates shows
core/epub_fingerprint.py               - a fingerprint of a book's content
core/genre_detect.py                   - Suggest Genres
core/history.py                        - the History journal (opt-in)
core/openlibrary_import.py             - builds the offline Open Library database from its dumps
core/openlibrary_local.py              - queries over that database
core/perf_log.py                       - the performance log
core/reader_html.py                    - chapter text for Read Book
core/redact_steps.py                   - the steps of the Redact recipe, and the save that keeps the original
core/xml_text.py                       - removes characters that XML cannot hold
gui/main_window.py                     - main window, menu bar, toolbar, file table, save logic
gui/tag_panel.py                       - the bulk-edit side panel (incl. cover preview)
gui/filename_parse_dialog.py           - the Parse Filename to Metadata dialog
gui/content_scan_dialog.py             - the Scan Content for Metadata dialog
gui/validation_dialog.py               - the Validate/Fix Issues dialog
gui/google_books_dialog.py             - the Import Metadata from Google Books dialog
gui/calibre_lookup_dialog.py           - the Calibre metadata lookup/review dialog
gui/ebook_convert_dialog.py            - the Import and Convert dialog (titled "Import to EPUB")
gui/polish_book_dialog.py              - the Polish Book dialog
gui/send_to_kobo_dialog.py             - the Send to Kobo (USB) dialog
gui/missing_space_dialog.py            - the Detect Missing Spaces dialog
gui/page_headers_dialog.py             - the Remove Running Headers and Page Numbers dialog
gui/manifest_rebuild_dialog.py         - the Rebuild Manifest dialog
gui/toc_generate_dialog.py             - the Generate Table of Contents dialog
gui/send_to_ereader_dialog.py          - the Send to eReader (Wireless) dialog
gui/open_library_dialog.py             - the Import Metadata from Open Library dialog
gui/isfdb_dialog.py                    - the Import Metadata from ISFDB (Local Database) dialog
gui/isfdb_settings_dialog.py           - Tools > ISFDB Database: where the database is, and Build from the backup
gui/cover_render.py                    - draws the actual placeholder cover image (QPainter/QImage)
gui/cover_generator_dialog.py          - the Generate Cover from Metadata dialog
gui/author_sort_dialog.py              - the Author Sort Conversion (batch) dialog
gui/series_number_dialog.py            - the Number Series dialog
gui/app_settings.py                    - persisted pattern history, last directory, custom genres/languages, Calibre location, column widths -- see "Notes on settings" above
gui/author_clean_dialog.py             - the Clean Up Authors dialog
gui/better_cover_dialog.py             - the Find Better Covers dialog
gui/compress_images_dialog.py          - the Compress Images dialog
gui/cover_quality.py                   - the cover size column: limits and texts
gui/genre_suggest_dialog.py            - the Suggest Genres dialog
gui/image_compress.py                  - JPEG compression with Qt
gui/manifest_dedupe_dialog.py          - the Deduplicate Manifest IDs dialog
gui/nav_repair_dialog.py               - the Repair Navigation dialog
gui/open_library_settings_dialog.py    - Tools > Open Library Database: where it is, and Build from the dumps
gui/preferences.py                     - the pages of Tools > Preferences
gui/read_book_dialog.py                - the Read Book window
gui/settings_adapter.py                - Export / Import Settings: the sections
gui/strip_description_html_dialog.py   - the Strip HTML from Description dialog
epubcli/main.py                        - the command line: parser and commands
epubcli/cmd_tags.py                    - info and set
epubcli/cmd_files.py                   - rename, move and convert
epubcli/cmd_redact.py                  - redact
epubcli/cmd_validate.py                - validate
epubcli/cmd_headers.py                 - headers
epubcli/fields.py                      - field names and value checks
epubcli/files.py                       - which files the arguments name
assets/icon.ico, icon.png              - the app icon (turned E)
assets/ai_badge.png                    - small badge for the credit line
CHANGELOG.md                           - version history, also shown in the program under Help > Changelog
ABOUT.md                               - shown in the program under Help > About
requirements.txt
build_exe.bat                          - Windows build script
test_core.py                           - automated test for the metadata engine
test_dates_ddc_cover.py                - automated test for pub date / DDC / cover image
test_author_sort.py                    - automated test for Author Sort / opf:file-as
test_author_sort_convert.py            - automated test for the Author(s) <-> Author Sort guess conversions
test_collection.py                     - automated test for the Collection field
test_calibre_lookup.py                 - automated test for the Calibre metadata lookup (fake subprocess calls)
test_calibre_tools.py                  - automated test for Calibre install-folder discovery
test_sigil_tools.py                    - automated test for Sigil detection + launch
test_ebook_convert.py                  - automated test for Import and Convert (fake subprocess calls)
test_ebook_polish.py                   - automated test for Polish Book (fake subprocess calls)
test_kobo_usb.py                       - automated test for Send to Kobo (USB)
test_save_errors.py                    - automated test for save-error diagnosis (path-length detection)
test_error_summary.py                  - automated test for the bounded per-book error preview helper
test_app_paths.py                      - automated test for the shared app-data-directory logic
test_crash_log.py                      - automated test for crash logging (append/trim/hook-chaining)
test_missing_space.py                  - automated test for Detect Missing Spaces
test_page_headers.py                   - automated test for the running-header / page-number repair (synthetic scanned books)
test_case_conversion.py                - automated test for case conversion transforms
test_open_library_lookup.py            - automated test for Open Library metadata + cover lookup (canned responses)
test_isfdb.py                          - automated test for the ISFDB build, lookups, Redact step, dialogs and menus (synthetic backup)
test_cover_generator.py                - automated test for placeholder-cover color/text decision logic
test_validation.py                     - automated test for validation + fix-application
test_validation_issue.py               - automated test for status classification
test_filename_parser.py                - automated test for the filename parser
test_content_scan.py                   - automated test for content-scan heuristics
test_content_scan_multilingual.py      - multilingual patterns, language, series, back matter, dialog
test_rename_pattern.py                 - automated test for the filename pattern engine
test_genres.py                         - automated test for the genre quick-pick logic
test_isbn.py                           - automated test for ISBN validation/conversion
test_google_books_lookup.py            - automated test for Google Books metadata + cover lookup (canned responses)
test_search_replace.py                 - automated test for the search/replace engine
test_undo.py                           - automated test for the undo stack
test_app_settings.py                   - automated test for settings persistence logic
test_main_window_overwrite.py          - automated test for the per-field overwrite-review wiring in the three metadata-lookup handlers
```

More tests are in the same folder (`test_*.py`) and in `tests/`. The dialogs for Rename / Export / Move, Search and
Replace, Change Case, Columns and About, and the Undo list, are in redactor_common.

## Possible extensions

These are not in this version:

- Export and import of metadata as CSV, for bulk edits in a spreadsheet.
- A check that each chapter's XHTML is well formed, as part of validation. It is left out so that loading stays fast.
