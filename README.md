# The ƎPUB Redactor (EPUB Redactor)

The EPUB Redactor is a desktop program for Windows and Linux. It edits the metadata of many EPUB books at the same time:
title, author, series, cover and more. You open a folder of books in a table, select some, and change them together. It
also repairs, renames and converts books, and prepares them for a Kobo e-reader.

Screenshots: [erlbon.github.io/epubredactor](https://erlbon.github.io/epubredactor/)

## Download

Get the [latest release](https://github.com/Erlbon/epubredactor/releases/latest):

| File | What it is |
| --- | --- |
| `epubredactor-setup.exe` | The Windows installer. It installs the program for you alone and needs no administrator rights. |
| `epubredactor.exe` | The Windows program as one file. It runs from any folder. |
| `epubredactor-linux-x86_64.tar.gz` | The Linux program (64-bit). |

- Windows can show the message "unrecognized app" the first time, because the program is not signed. Click
  **More info**, then **Run anyway**.
- **Help > Check for Updates…** gets new versions on Windows. On Linux, download the new file yourself.
- [CHANGELOG.md](CHANGELOG.md) lists what changed in each version.

## What it can do

- Edit the metadata of one book or many books at once, in a table and a side panel.
- Look up missing metadata and covers on Google Books, Open Library, ISFDB and Calibre.
- Read metadata from filenames, from folder names and from the text of the book.
- Check books for structural problems and repair many of them.
- Rename books from their metadata, or move them into folders.
- Convert MOBI, AZW3, DOCX and other formats to EPUB, with Calibre.
- Run a list of repairs in one step (**Redact**).
- Send books to a Kobo by USB, or to an e-reader through a web page.
- Do much of this from the [command line](#command-line).

## What you need

- Windows (64-bit) or Linux (x86_64).
- [Calibre](https://calibre-ebook.com) (free, optional), for conversion, **Polish Book** and the Calibre lookup.
- [Sigil](https://sigil-ebook.com) (free, optional), to edit the text and structure of a book by hand.
- An internet connection (optional), for the online lookups.

If Calibre or Sigil is not found, the program offers to download it or to locate it.

## Before you start

> [!WARNING]
> Keep a copy of your books in another place. The program writes to your files, and **Save All** keeps no copy of the
> old version. There is no warranty (GPL-3.0).

What happens to your files:

| What you do | What happens to the old file | The way back |
| --- | --- | --- |
| **Save All**, **Save Selected** | The program overwrites it. | No copy of the file. **Edit > Undo** and a new save bring back metadata and covers, until you refresh the list or close the program. **Tools > History…** can restore text fields later, if History was on. |
| **Redact** | It goes to the Recycle Bin (Trash on Linux). | Restore it from the Recycle Bin. |
| **Polish Book**, in place | It goes to the Recycle Bin. | Restore it from the Recycle Bin. |
| **Import and Convert…** | The program keeps it, unless you change that in Preferences. | See [Convert other formats](#convert-other-formats-to-epub). |
| Rename, move | It gets a new name or folder. | **File > Undo Last Rename** |
| **Delete Files (Recycle Bin)…** | It goes to the Recycle Bin. | Restore it from the Recycle Bin. |
| **Send to Kobo**, same filename | The program replaces the copy on the Kobo. | None on the Kobo. Your own file does not change. |

The Recycle Bin does not work on network drives and removable drives. The program then does not delete the file:

- **Redact** and **Polish Book** keep the original beside the book, with `.redact-orig` in its name.
- **Delete Files** leaves the file where it is and says so.

## Main tasks

### Open books

1. Choose **File > Open Folder…** (Ctrl+Shift+O), or **File > Open Files…** (Ctrl+O).
2. Choose the folder or the files. In the folder window, Ctrl+click or Shift+click selects several folders.

- **Open Folder** replaces the list. **Open Files** adds to it. You can also drop files and folders on the window, which
  adds them.
- **File > Include Subfolders** decides if the program also looks in subfolders. The same box is on the toolbar.
- When the program starts, it opens the books from your last session. It skips books that are no longer there.
- **View > Refresh List** (F5) reads all books again and finds new files in their folders.

> [!WARNING]
> Save your work before you refresh, clear or replace the list. The program asks first, but then it discards unsaved
> changes, and you cannot get them back.

### Edit metadata

1. Select one or more books in the table.
2. In the side panel, type the new values. A tick marks each field that you change.
3. Click **Apply** (Ctrl+Enter). The books are now changed in memory, not on disk.
4. Save the books: see [Save](#save).

- Fields without a tick stay as they are.
- `<multiple values>` means that the selected books differ. Click in the field and turn the mouse wheel to see each value.
- You can also type directly in the table. Tab goes to the next field, and Enter goes to the next row.
- If you forget **Apply**, your text is not lost. The program applies it when you select other books or save.
- **Edit > Undo** (Ctrl+Z) takes back edits in memory, up to 50 steps.

### Save

> [!WARNING]
> Check your changes before you save. **Save All** overwrites the original files and keeps no copy of them. To keep
> the originals, use **File > Save As…**.

- **File > Save All** (Ctrl+S) writes all changed books to their own files. Rows with unsaved changes have a colour.
- To save only some books, select them, right-click and choose **Save Selected**.
- **File > Save As…** (Ctrl+Shift+S) writes a copy of every book in the list to a folder that you choose. The originals do
  not change. If a name is taken, the copy gets a number.

If a save fails, the **Status** column shows **SAVE FAILED**. Hold the mouse over it to read the reason. **Save All** skips
that book from then on. Double-click the status to try again.

### Undo a save with History

History is off by default, and it records nothing while it is off.

1. Choose **Tools > Preferences…** and open the **History** page.
2. Tick **Keep a history of tag changes**. From now on, the program records the old and new text of each saved field.
3. To restore a book, choose **Tools > History…** and select the change.
4. Click **Restore Old Values…**. The program writes the old values to the file.

- History works after you close the program too. The command line and **Redact** follow the same setting.
- It keeps up to 50,000 changes, for up to 90 days, in `epubredactor_journal.jsonl` next to the settings file.
- It does not keep covers. It cannot restore a field that is longer than 20,000 characters.
- It follows a book that you rename or move with the program.
- A restored book loses its unsaved edits, because the program reads it again from disk.
- **Delete History…** on the same page sends the record to the Recycle Bin. You cannot restore older changes after that.

### Run Redact

**Redact** runs a list of steps (the recipe) on each book: repairs, metadata from filenames and text, lookups, authors and
cover. It applies what is certain. It lists guesses below the confidence threshold (90%) under **Needs review**.

> [!WARNING]
> Check the recipe before you run Redact on many books. Redact saves each changed book at once. The original goes to the
> Recycle Bin, and you can restore it from there. **Edit > Undo** does not take back a Redact.

1. Choose **Edit > Edit Redact Recipe…** and tick the steps that you want.
2. Save your changes. Redact skips books that have unsaved changes, and books with DRM.
3. Select the books. If you select none, the program asks if it can redact all of them.
4. Choose **Edit > Redact** (Ctrl+Shift+E).
5. Read the report.

**Rename by pattern**, **Move into folders** and **Remove running headers and page numbers** are off until you tick
them. **File > Undo Last Rename** reverses the renames and moves.

### Rename books or move them into folders

> [!WARNING]
> Check the preview before you apply. The program changes the files on disk at once. **Rename files in place** also saves
> unsaved changes first. **File > Undo Last Rename** puts the names back. It does not undo that save.

1. Select the books. If you select none, the program uses all the books that the table shows.
2. Choose **File > Rename / Export / Move…** (Ctrl+E).
3. Type a pattern, for example `%series% %series_index% - %title%`. Double-click a field in the list to insert it.
4. Choose what to do:
   - **Rename files in place**
   - **Export renamed copies to a folder** (the originals do not change)
   - **Move into folders under a library root**. Here a `/` in the pattern makes a folder.
5. Check the preview, then apply.

- The program never overwrites another file. If a name is taken, the new name gets a number: `Book (2).epub`.
- An empty field leaves no loose dash. Characters that Windows does not permit are removed.
- The program can add zeros to the series number, so that names sort correctly (`5.5` becomes `05.5`).
- A move to another drive is a checked copy. The original then goes to the Recycle Bin. **Undo Last Rename** cannot
  reverse such a move: restore the original from the Recycle Bin.

To rename one file, select it and press F2, or double-click its name. The program refuses a name that is not valid or is
taken. It always keeps the extension.

### Convert other formats to EPUB

**File > Import and Convert…** converts MOBI, AZW, AZW3, DOCX, RTF, TXT, FB2 and more with Calibre. The new EPUB is beside the
original, and it opens in the list. PDF is not offered, because the results are often bad.

> [!WARNING]
> Read **Tools > Preferences… > Conversion** before you change what happens to the originals. If you choose
> **Send it to the Recycle Bin**, you can restore them only from there.

| Setting for the original | Result |
| --- | --- |
| **Keep it where it is** (default) | The original does not change. |
| **Move it to a quarantine folder** | It goes to a folder `converted originals` with the date. A log lists every move. |
| **Send it to the Recycle Bin** | You can restore it from the Recycle Bin. |

- The program checks the new EPUB before it moves an original. If the check fails, the original stays.
- It leaves an original in place if someone changed the file in the last 10 minutes. You can change that time.
- A **dry run** lists what would happen and changes nothing.
- When **Open Folder** finds other formats, the program offers to convert them. On the same page, you can choose that it
  converts without a question, or never offers.

### Look up metadata

1. Select the books.
2. Choose **Metadata > Look Up**, then a source.
3. Check the results. Untick each book that you do not trust.
4. Click **Apply**. If a new value would replace another value, a second window lets you choose per field.
5. Save the books.

| Source | What you get |
| --- | --- |
| **Google Books…** | Title, authors, publisher, year, ISBN, genre, language, description and cover |
| **Open Library…** | Title, authors, publisher, year, ISBN, genre and cover |
| **Open Library (Local Database)…** | The same kind of data without a network, and the language. It has no genre. |
| **ISFDB (Local Database)…** | Series and series number, authors, publisher, date and language. Science fiction, fantasy and horror only. |
| **Calibre…** | What the metadata sources in your own Calibre find. It can take 30 seconds per book. |

Google Books and Open Library permit a limited number of searches. If they refuse, wait some minutes and try again.

For a local database, download the data yourself. Then build the database with **Tools > Open Library Database…** or
**Tools > ISFDB Database…**. Each window gives the link and the steps.

- The [ISFDB](https://www.isfdb.org) build takes some minutes and keeps about 150 MB.
- The Open Library build takes much longer. It needs about 5 to 6 GB while it runs, and keeps 2 to 3 GB.

### Get metadata from the book itself

- **Metadata > Parse Filename…** (Ctrl+I) reads fields from the filename with a pattern. It starts with the pattern that
  fits most of your files. A pattern with `/` also reads folder names.
- **Metadata > Scan File Content…** reads the first and last pages of each book. It looks for ISBN, publisher, author,
  year, DDC, language and series, in English, Norwegian, Italian, German and French.
- **Metadata > Suggest Genres…** proposes genres from the folder, description, first pages and DDC number. It adds genres
  and never removes one.

These are best guesses. Check each value before you click **Apply**.

### Work with covers

- The side panel shows the cover of the first selected book. **Add/Replace**, **Generate** and **Delete** change the cover
  of all selected books.
- **Metadata > Cover > Find Better Covers…** looks for a larger cover on Open Library. It needs an ISBN.
- **Metadata > Cover > Generate Cover from Metadata…** draws a plain cover with title, author and series.
- **Flag as Junk** marks a bad cover, and every other book in the list with the same image.
  **Metadata > Cover > Regenerate Junk Covers…** then draws new covers for all of them.
- The **Cover** column shows the size. It is yellow for a cover under 1000 pixels high, and red for no cover.

Covers change on disk only when you save.

### Check and repair books

The program checks each book when it opens. The **Status** column shows the result:

| Status | Meaning |
| --- | --- |
| **OK** | No problems. |
| **ISSUES** | Warnings only. |
| **DRM** | The book is copy-protected. The program never removes DRM. |
| **INVALID** | The book is damaged, or some programs cannot open it. |

> [!WARNING]
> Keep a copy of a book before you save a repair. **Edit > Undo** does not cover repairs to the structure or text of a
> book, and **Save All** overwrites the old file. Before you save, **View > Refresh List** discards the repair and all other unsaved changes.

Double-click a status to see the problems, or use the **Repair** menu:

| Command | What it does |
| --- | --- |
| **Validate and Fix…** | Shows the problems and repairs those that are safe to repair. |
| **Rebuild Manifest…** | Removes references to files that are not in the book. It cannot bring the files back. |
| **Deduplicate Manifest IDs…** | Gives each item in the book's file list its own id. |
| **Repair Navigation…** | Removes broken guide references, and files that nothing in the book uses. |
| **Find Duplicates…** | Shows books that you have more than once. You choose what goes to the Recycle Bin. |
| **Generate Table of Contents…** | Builds a table of contents from the headings. |
| **Detect Missing Spaces…** | Finds text such as `Hello.World` in Title and Series. |
| **Remove Running Headers and Page Numbers…** | Removes printed page headers from the text of a scanned book, and joins the sentences that they cut. |
| **Strip HTML from Description…** | Turns the description into plain text. |
| **Clean Up Authors…** | Tidies names, roles, duplicates and sort names. |
| **Polish Book…** | Runs Calibre's clean-up: punctuation, fonts, images, CSS, soft hyphens, jacket page, EPUB2 to EPUB3. |
| **Compress Images…** | Makes JPEG images smaller. |
| **Set Blank Language to Default…** | Fills a blank or unknown language with your default. |

> [!WARNING]
> Choose the quality in **Compress Images…** with care. The pictures lose quality, and a saved book has no copy of the old
> ones. **Edit > Undo** works only until you refresh the list or close the program.

> [!WARNING]
> Check your choices in **Polish Book…** before you start. With **Polish files in place**, it writes to the files at once.
> The originals go to the Recycle Bin. To leave the originals alone, choose **Export polished copies to a folder**.

**Send > Open in Sigil…** opens a book in Sigil for repairs by hand. Save the book here first. If you save in both programs,
the last save overwrites the other.

### Send books to an e-reader

> [!WARNING]
> Untick **Replace a book with the same file name already on the Kobo** if you want to keep the book that is there. The
> box is ticked at the start. A replaced book does not go to a Recycle Bin.

To send books to a Kobo:

1. Connect the Kobo by USB, and permit file transfer on the Kobo.
2. Select the books.
3. Choose **Send > Send to Kobo (USB)…**, then the Kobo in the list.
4. Click **Send**.

If a book has unsaved changes, the program asks if you want to save it first.

To send a book through the web, use a server such as [send2ereader](https://github.com/daniel-j/send2ereader):

1. Select the book and choose **Send > Send to eReader (Wireless)…**.
2. Open the same server in the e-reader's browser. It shows a key.
3. Click **Open Server + Folder**. The server page and the book's folder open.
4. Type the key on the page, and drag the book to it.

### Delete books

> [!WARNING]
> Check your selection before you delete. **Delete Files (Recycle Bin)…** takes the files off your disk. You can restore
> them from the Recycle Bin.

- **File > Delete Files (Recycle Bin)…** (Shift+Delete) asks first and lists the files.
- The Delete key asks what you want: **Remove from List** (the files stay on disk), **Delete Files** or **Cancel**.
- **File > Remove from List** takes the books off the list at once. The files stay on disk, but unsaved changes to those
  books are lost.

## More features

**Table and view**

- Click a column header to sort. Drag it to move the column. **Tools > Columns…** shows and hides columns.
- The program remembers the order, width and visibility of the columns. The side panel shows the same fields in the
  same order.
- **Edit > Filter List** (Ctrl+F) shows only the books whose filename or title contains your text. If you select no book,
  tools work only on the books that you see.
- **View > Command Palette…** (Ctrl+K) finds any command by name.
- The zoom control at the right of the toolbar changes the text size. Click the percentage to go back to 100%.
- **View > Show Metadata Panel**, or **Panel** on the toolbar, shows or hides the side panel.
- **File > Read Book…** shows the text of one book. It never writes to the book.

**Editing**

- **Edit > Search and Replace…** (Ctrl+H) works on every column, with plain text or regular expressions. On **Filename**,
  it renames the files on disk at once. **File > Undo Last Rename** reverses that.
- **Edit > Change Case…** makes upper case, lower case, title case or sentence case.
- **Metadata > Convert Author Sort…** turns "First Last" into "Last, First", or the reverse. Check the result: some names
  come out wrong.
- **Metadata > Number Series…** gives the selected books numbers in their order in the table.
- The **+** button beside Genre adds a genre from a list. The one beside Language replaces the language.
- Put a semicolon between several authors or genres.

**Fields**

- The fields are Title, ISBN, Author(s), Author Sort, Series, Series #, Collection, Genre, Publisher, Year, Month, Day,
  DDC, Language and Description.
- The program writes the series in the Calibre form and in the EPUB3 form, so that Kobo and Calibre can both read it.
- **Collection** is for a group of books without numbers, such as a box set.

## Settings

- The program keeps its settings in one file, `epubredactor_settings.ini`. On Windows, it is next to the program. On
  Linux, it is in `~/.config/epubredactor`.
- **File > Export Settings…** and **File > Import Settings…** copy your settings to another computer. You choose the
  parts. The **History** part can switch the recording on or off.
- **Tools > Genres…** and **Tools > Languages…** change the lists. A built-in entry that you remove is only hidden:
  **Restore Hidden Defaults** brings it back.

## Menus and shortcuts

| Menu | Commands |
| --- | --- |
| **File** | Open Files, Open Folder, Include Subfolders, Import and Convert, Save As, Save All, Rename File, Undo Last Rename, Rename / Export / Move, Read Book, Export Settings, Import Settings, Remove from List, Clear List, Delete Files (Recycle Bin), Exit |
| **Edit** | Undo, Redo, Apply to N Selected, Redact, Edit Redact Recipe, Search and Replace, Change Case, Filter List |
| **View** | Show Metadata Panel, Zoom In, Zoom Out, Reset Zoom, Text Wrapping, Refresh List, Command Palette |
| **Metadata** | Parse Filename, Scan File Content, Look Up, Suggest Genres, Convert Author Sort, Number Series, Cover |
| **Repair** | See [Check and repair books](#check-and-repair-books) |
| **Send** | Send to Kobo (USB), Send to eReader (Wireless), Open in Sigil |
| **Tools** | Preferences, Open Library Database, ISFDB Database, Columns, Genres, Languages, History, Enable Performance Logging, Open Performance Log |
| **Help** | Changelog, Credits, Check for Updates, About The ƎPUB Redactor |

Right-click a book for the commands that you use most. Right-click a column header to hide the column.

| Action | Shortcut |
| --- | --- |
| File > Open Files | Ctrl+O |
| File > Open Folder | Ctrl+Shift+O |
| File > Save As | Ctrl+Shift+S |
| File > Save All | Ctrl+S or Ctrl+Shift+A |
| File > Rename File | F2 |
| File > Rename / Export / Move | Ctrl+E |
| Remove from List or Delete Files (asks which) | Delete |
| File > Delete Files (Recycle Bin) | Shift+Delete |
| Edit > Undo / Redo | Ctrl+Z / Ctrl+Y |
| Edit > Apply to N Selected | Ctrl+Enter |
| Edit > Redact | Ctrl+Shift+E |
| Edit > Search and Replace | Ctrl+H |
| Edit > Filter List | Ctrl+F |
| View > Zoom In / Zoom Out / Reset Zoom | Ctrl++ / Ctrl+- / Ctrl+0 |
| View > Refresh List | F5 or Ctrl+R |
| View > Command Palette | Ctrl+K |
| Metadata > Parse Filename | Ctrl+I |
| Tools > Preferences | Ctrl+, |
| Exit | Alt+F4 |

If a command cannot do anything, the status bar at the bottom says why.

## Command line

The program is also a command-line tool: `epubredactor` on Linux, `epubredactor.exe` on Windows. If the first argument is
a command name, the program runs that command and opens no window. With no command, the window opens.

> [!WARNING]
> Preview each command that writes with `--dry-run` first. Several commands change your files at once, and the command
> line has no undo.

| Command | What it does to your files |
| --- | --- |
| `info` | Nothing. It reads only. |
| `set`, `validate --fix` | Overwrites each changed book. It keeps no copy. |
| `redact`, `headers --fix` | Saves each changed book. The original goes to the Recycle Bin, or to `--trash-dir`. |
| `rename`, `move` | Renames or moves files. It never overwrites another file. |
| `convert` | Makes new files. With `--trash-original`, it sends the originals to the Recycle Bin. |

```
epubredactor info      PATH...  [--fields LIST | --all]
epubredactor set       PATH...  -s FIELD=VALUE ... [--clear FIELD ...] [-n]
epubredactor rename    PATH...  [-p PATTERN] [--zero-pad N] [--ascii] [-n]
epubredactor move      PATH...  -p PATTERN [--root FOLDER] [--copy] [--zero-pad N] [--ascii] [-n]
epubredactor convert   PATH...  [--trash-original] [-n]
epubredactor redact    [PATH...] [--recipe FILE] [--enable STEP] [--disable STEP] [--threshold N]
                                 [--trash-dir FOLDER] [-n] [--list-steps]
epubredactor validate  PATH...  [--fix] [-n]
epubredactor headers   PATH...  [--fix] [--no-join] [--trash-dir FOLDER] [-n]
```

`epubredactor --help` lists the commands. `epubredactor COMMAND --help` lists the options of one command.

The command line uses the same code and the same settings file as the window. That includes your Redact recipe, library
folder, local databases and Calibre folder.

### Options every command has

| Option | Meaning |
| --- | --- |
| `PATH...` | One or more EPUB files, folders or wildcards (`D:\Books\Dune*.epub`). See below. |
| `-R`, `--no-recurse` | For a folder, look only at the files directly in it. |
| `--json` | Print one JSON document and no other text: see [JSON output](#json-output). |
| `-q`, `--quiet` | Show no progress and no warnings. Errors still show. |
| `-o FILE`, `--output FILE` | Write the result to FILE, not to the screen. An existing FILE is overwritten. The file is complete when the program ends. |
| `-n`, `--dry-run` | Show what would happen and change nothing. Every command that can change files has it. |
| `-h`, `--help` | Show help for the program or for one command. |
| `--version` | Show the version. Use it without a command. |

How the program reads `PATH`:

- It searches a folder and its subfolders for `.epub` files. `convert` looks for the other e-book formats.
- It always uses a file that you name.
- If one path matches nothing, the command stops with exit code 2 and changes no file.
- It takes `[` and `]` in a name as normal characters.
- It does not follow a link or junction to another folder.

With more than one file, the program prints progress lines such as `[3/20] name.epub` to stderr.

### info

`epubredactor info PATH... [--fields LIST | --all]`

Shows the status, cover and metadata of each book. The status is `OK`, `ISSUES`, `INVALID`, `DRM`, or the reason why the
book did not open. Only fields with a value are listed.

| Option | Meaning |
| --- | --- |
| `--fields LIST` | The fields to show, with commas: `--fields title,authors,series`. Default: `title, authors, series, series_index, year`. |
| `--all` | Show every field that has a value. |

The exit code is 1 if the program could not read a book.

### set

`epubredactor set PATH... -s FIELD=VALUE [-s ...] [--clear FIELD ...] [-n]`

Sets or empties fields and saves each book.

> [!WARNING]
> Run `set` with `-n` first. It overwrites each changed book and keeps no copy of the old file. If History is on, you can
> restore text fields in the program.

| Option | Meaning |
| --- | --- |
| `-s FIELD=VALUE`, `--set FIELD=VALUE` | Set a field. Repeat it for more fields. Put `;` between authors or genres: `-s "authors=Frank Herbert; Brian Herbert"`. |
| `--clear FIELD` | Empty a field. Repeat it for more fields. |
| `-n`, `--dry-run` | Show the old and new values and save nothing. |

**Fields:** `title`, `isbn`, `authors`, `author_sort`, `series`, `series_index`, `collection`, `genres`, `publisher`,
`year`, `month`, `day`, `ddc`, `language`, `description`.

Upper and lower case are the same in a field name. Other common names also work: `author`, `Author(s)`, `genre`, `tags`,
`Series #`, `series_number`, `pub_year`. You can use spaces, hyphens, underscores or nothing between words.

**Checks:** the program checks all fields and values before it changes a book. A bad one stops the command with exit code 2.

- `isbn` must be a valid ISBN-10 or ISBN-13. The program removes hyphens.
- `series_index` is a number (`2`, `2.5`).
- `year` has four digits, `month` is 1 to 12, and `day` is 1 to 31.
- `language` is a language code (`en`, `eng`, `nb`, `en-GB`).
- Control characters are refused. Line breaks and tabs are permitted only in `description`.
- If you use `-s` and `--clear` on the same field, `--clear` wins.

**Values that an EPUB cannot hold:** a series number needs a series. A month needs a year, and a day needs a year and a
month. Without them, the book is `failed` and does not change.

After each save, the program reads the book again. If a value is not there, the book is `failed`, and `not_stored` names the
field. An example is an ISBN that you clear, but that is also the book's main identifier.

A book with DRM is changed too, with a warning. Only its metadata changes.

**Results:** `changed`, `unchanged`, `planned` (dry run) or `failed`.

### rename

`epubredactor rename PATH... [-p PATTERN] [--zero-pad N] [--ascii] [-n]`

Renames each book from its metadata, in its own folder.

> [!WARNING]
> Run `rename` with `-n` first. The command line has no undo, and **File > Undo Last Rename** does not know these renames.

| Option | Meaning |
| --- | --- |
| `-p PATTERN`, `--pattern PATTERN` | The new name without `.epub`. Default: `"%series% %series_index% - %title%"`. Put it in quotation marks. |
| `--zero-pad N` | Give the series number N digits: `--zero-pad 2` gives `02`. `--zero-pad 0` adds none. Default: the choice in the program's rename window. |
| `--ascii` | Use only plain letters: é becomes e, æ becomes ae, other symbols are dropped. It is also on if it is on in the rename window. |
| `-n`, `--dry-run` | Show the new names and rename nothing. |

**Tokens:** `%title%`, `%isbn%`, `%authors%`, `%author_sort%`, `%series%`, `%series_index%`, `%collection%`, `%genres%`,
`%publisher%`, `%year%`, `%month%`, `%day%`, `%ddc%`, `%language%`. The older `%tags%`, `%pub_year%`, `%pub_month%` and
`%pub_day%` also work.

- `rename` never overwrites a file. If a name is taken, the new name gets `(2)`, `(3)` and so on.
- An unknown token stops the command with exit code 2.
- The pattern cannot contain `/` or `\`. Use `move` to make folders.
- A book is `skipped` if the pattern gives it an empty name, and `unchanged` if it already has the name.
- In a batch file, write `%%` for each `%`: `-p "%%series%% %%title%%"`.

### move

`epubredactor move PATH... -p PATTERN [--root FOLDER] [--copy] [--zero-pad N] [--ascii] [-n]`

Moves or copies each book into folders under your library folder. A `/` in the pattern makes a folder:
`"%authors%/%series%/%title%"`.

> [!WARNING]
> Run `move` with `-n` first. The command line has no undo. A move to another drive makes a checked copy and sends the
> original to the Recycle Bin.

| Option | Meaning |
| --- | --- |
| `-p PATTERN`, `--pattern PATTERN` | Required. The path under the library folder, with `%field%` tokens. |
| `--root FOLDER` | The library folder. It must exist. Default: the one that you chose in the program. |
| `--copy` | Copy and leave the originals. |
| `--zero-pad N`, `--ascii` | The same as for `rename`. |
| `-n`, `--dry-run` | Show where each book would go and change nothing. |

- `move` makes missing folders. It never overwrites a file: a taken name gets `(2)`.
- It refuses a path outside the library folder, and a path that is too long.
- A book is `skipped` if the pattern gives it an empty name.

### convert

`epubredactor convert PATH... [--trash-original] [-n]`

Converts MOBI, AZW, AZW3, KFX, DOCX, ODT, RTF, TXT, FB2, CBZ and other formats to EPUB. It needs Calibre. The new file has
the same name with `.epub`, beside the original.

> [!WARNING]
> Use `--trash-original` only if you do not need the originals. They go to the Recycle Bin after the program has read the
> new EPUB. If it cannot read the EPUB, or the Recycle Bin refuses, the original stays.

| Option | Meaning |
| --- | --- |
| `--trash-original` | Send each original to the Recycle Bin after the conversion. |
| `-n`, `--dry-run` | Show what would be converted and change nothing. |

`convert` never overwrites a file. It skips a file in these cases:

- an EPUB of that name exists
- the file is an EPUB, or a format that Calibre does not convert
- another file in the same run makes the same EPUB.

**Results:** `converted`, `skipped`, `planned` or `failed`. The new path is in `new_path`. Without Calibre, the command
stops with exit code 1.

### redact

`epubredactor redact [PATH...] [--recipe FILE] [--enable STEP] [--disable STEP] [--threshold N] [--trash-dir FOLDER] [-n] [--list-steps]`

Runs the Redact recipe, the same steps as **Edit > Redact** in the program. Guesses below the confidence threshold are listed
under "needs review" and not applied.

> [!WARNING]
> Run `redact` with `-n` first. It saves each changed book at once. The original goes to the Recycle Bin, or to the folder
> in `--trash-dir`, and you can restore it from there.

| Option | Meaning |
| --- | --- |
| `--recipe FILE` | Use this recipe (a JSON file), not the one saved in the program. A file that is not a recipe is refused with exit code 2. |
| `--enable STEP` | Turn a step on for this run. You can repeat it. |
| `--disable STEP` | Turn a step off for this run. You can repeat it. |
| `--threshold N` | The confidence that a guess needs: `0` to `1` (`0.9`), or a percentage (`90`, `90%`). A number above 1 and below 5 needs a `%`. |
| `--trash-dir FOLDER` | Move the originals to this folder, not to the Recycle Bin. The program makes the folder. |
| `-n`, `--dry-run` | Show what would change and save nothing. |
| `--list-steps` | Show the steps and which are on, then stop. It needs no `PATH`. |

**Steps:** `validate_fix`, `dedupe_manifest_ids`, `rebuild_manifest`, `repair_navigation`, `generate_toc`,
`remove_page_headers`, `strip_description_html`, `language`, `path_tags`, `scan_isbn`, `scan_publisher`, `scan_year`,
`scan_series`, `metadata_lookup`, `clean_authors`, `cover`, `rename`, `move_into_folders`.

- If you saved no recipe in the program, the default steps run.
- A dry run leaves out `rename` and `move_into_folders`, because they need the saved file. The report says so.
- A book with DRM is left as it is.
- The cover step cannot draw a cover here. It uses only covers that it finds. Drawing a cover needs the window.
- The exit code is 1 if a book failed. A book that needs review is not a failure.

### validate

`epubredactor validate PATH... [--fix] [-n]`

Checks the structure of each book and lists the problems. With `--fix`, it repairs what it can and saves the book.

> [!WARNING]
> Run `validate --fix` with `-n` first. It overwrites each repaired book and keeps no copy of the old file.

| Option | Meaning |
| --- | --- |
| `--fix` | Repair the fixable problems and save the book. A book with DRM is repaired too, with a warning. |
| `-n`, `--dry-run` | With `--fix`: list what would be repaired and change nothing. |

- `fixed` lists only the repairs that are in the saved file.
- If a book cannot be saved, its message says `not saved`.
- The exit code is 1 if a book still has errors or warnings, or could not be read. DRM alone is not a failure.

### headers

`epubredactor headers PATH... [--fix] [--no-join] [--trash-dir FOLDER] [-n]`

Finds printed page headers and page numbers in the text of scanned books. It reports a book only if a heading repeats and
the page numbers rise through the whole book. Without `--fix`, it writes nothing.

> [!WARNING]
> Run `headers` without `--fix` first and read the examples. With `--fix`, it saves each changed book at once. The original
> goes to the Recycle Bin, or to `--trash-dir`.

| Option | Meaning |
| --- | --- |
| `--fix` | Remove the headers and page numbers and save the book. |
| `--no-join` | Do not join the sentences that a page break cut in two. |
| `--trash-dir FOLDER` | With `--fix`: move the originals to this folder, not to the Recycle Bin. |
| `-n`, `--dry-run` | With `--fix`: report only and change nothing. |

**Results** without `--fix`: `found`, `clean` or `failed`. The exit code is 1 if a book still has page headers, or could not be read.

### JSON output

`--json` prints one document: `{"results": [...], <summary fields>, "warnings": [...], "errors": [...]}`.

- It uses only ASCII characters. Other characters are `\uXXXX` escapes, which every JSON reader understands.
- If a command stops early, the document still shows what was done, with an entry in `errors`.

| Command | Each entry in `results` | Summary fields |
| --- | --- | --- |
| `info` | `path`, `status`, `has_cover`, `issues` (a count), `fields` (name to value) | `files`, `failed` |
| `set` | `path`, `status`, `changes` (field to `{old, new}`), `message`, `not_stored` (only if a value was not stored) | `files`, `failed`, `dry_run` |
| `rename`, `move` | `path`, `status`, `new_path`, `message` | `files`, `failed`, `dry_run`, and `pattern` or `root` |
| `convert` | `path`, `status`, `new_path`, `message` | `files`, `failed`, `dry_run` |
| `redact` | `file`, `path`, `status`, `applied`, `needs_review` (step, value, confidence, reason), `failures`, `notes`, `skipped`, `not_saved` | `files`, `failed`, `needs_review`, `cancelled`, `confidence_threshold`, `run_notes`, `dry_run` |
| `redact --list-steps` | `step`, `label`, `enabled` | `confidence_threshold` |
| `validate` | `path`, `status`, `problem`, `issues` (code, severity, message, fixable), `fixed`, `issues_after`, `message` | `files`, `problems`, `fix`, `dry_run` |
| `headers` | `path`, `status`, `headers`, `removed`, `joined`, `hyphenated`, `hyphen_words`, `confidence`, `headings`, `examples`, `message` | `files`, `found`, `failed`, `fix`, `dry_run` |
| `headers --fix` | the same as `redact` | the same as `redact` |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Done. Skipped and unchanged files are not failures. |
| 1 | Some books failed or have problems, or `convert` did not find Calibre. |
| 2 | Bad arguments, an unknown field or step, or no files found. The reason is on stderr. |
| 70 | An internal error in the program. The details are on stderr. |
| 130 | You stopped the command with Ctrl+C. |

### Using it from scripts and scheduled tasks (Windows)

`epubredactor.exe` is a window program, so Windows shells treat it differently:

- In a terminal, its output shows, and `>` and `|` work.
- An interactive shell does not wait for it. The prompt can come back before the output.
- A script cannot read the output directly.

So in a script, write the result to a file with `--output`, wait for the program, and read the exit code.

```
:: batch file (cmd waits for the program in a batch file; %errorlevel% is the exit code)
epubredactor.exe validate "D:\Books" --json --output "%TEMP%\validate.json"
if errorlevel 1 echo some books have problems

:: interactive cmd: start /wait waits and keeps the exit code
start /wait epubredactor.exe redact "D:\Incoming" --quiet --trash-dir "D:\Trash"

# PowerShell: wait with Start-Process, read .ExitCode
$p = Start-Process epubredactor.exe -ArgumentList 'validate','D:\Books','--json','-o','C:\Temp\validate.json' -Wait -PassThru
$p.ExitCode
(Get-Content C:\Temp\validate.json -Raw | ConvertFrom-Json).results | Where-Object problem

# PowerShell: piping to Out-Null also waits
epubredactor.exe convert "D:\Incoming" --trash-original | Out-Null; $LASTEXITCODE
```

Task Scheduler waits for the program and records its exit code. On Linux, the output goes to the terminal and to pipes as
usual.

### Examples

Show what is in a folder:

```
epubredactor info "D:\Books\Herbert" --all
```

Preview a change, a rename and a move (`-n` changes nothing; remove it to run the command):

```
epubredactor set "D:\Books\Herbert" -s series="Dune Chronicles" -n
epubredactor set dune.epub -s isbn=978-0-441-17271-9 -s series_index=1 -n
epubredactor rename "D:\Books\Herbert" -p "%authors% - %title%" --ascii -n
epubredactor move "D:\Incoming" -p "%authors%/%series%/%series_index% - %title%" --zero-pad 2 --root "D:\Library" -n
epubredactor redact "D:\Incoming" --disable metadata_lookup --trash-dir "D:\Trash" -n
```

> [!WARNING]
> Make a copy of your books before you run the next two commands. The first sends the original files to the Recycle Bin.
> The second overwrites the books that it repairs, and there is no way back.

```
epubredactor convert "D:\Incoming" --trash-original
epubredactor validate "D:\Books" --fix --json -o report.json
```

## Help and contact

- If the program crashes, it writes `epubredactor_crash.log` next to the settings file. Attach it to your report.
- Questions, bugs and ideas: [open an issue](https://github.com/Erlbon/epubredactor/issues).
- To build or change the program, read [docs/DEVELOPING.md](docs/DEVELOPING.md).

The first letter of the name is a turned E. It is part of the name only: search for "EPUB Redactor".

## Licence

The program has the [GNU General Public License v3.0 or later](LICENSE). It uses PyQt6, which Riverbank Computing
licenses under GPL v3 or a paid licence. [CREDITS.md](CREDITS.md) lists the other projects that it uses.
