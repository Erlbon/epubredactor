**Redact:** to put something into a particular written form. (An old meaning of the word: to collect and arrange works or ideas into one whole.)

### What it is

The ƎPUB Redactor (EPUB Redactor) is a desktop program for Windows and Linux. It edits the metadata of many EPUB books at the same time. It was made to prepare books for Kobo e-readers.

You open a folder of books in a table, select some, and change them together. With Calibre installed, it can also convert other formats and look up metadata.

> **Warning:** Keep a copy of your books in another place. **File > Save All** overwrites the original files and keeps no copy of them. **Edit > Redact** sends the originals to the Recycle Bin (Trash on Linux), and you can restore them from there.

### Why it was made

Many EPUB tools are old, and they edit one file at a time. That takes too long for a whole series of books.

[Calibre](https://calibre-ebook.com/) is the most complete tool. But it copies all your books into its own library first. The EPUB Redactor edits the files in the folders where you keep them.

For format conversion and some lookups, it uses the Calibre on your computer. So you get those functions without a Calibre library.

The table and the side panel follow the design of [Mp3tag by Florian Heidenreich](https://www.mp3tag.de/en/). Mp3tag does for MP3 files what this program does for EPUB files. If you use Mp3tag, please give its author a donation.

### How it was made

The idea and the design are the author's own, and more than 10 years old. The code is written with Claude AI. The author uses the time saved for testing, also of unusual cases.

The program code and the full list of changes are public. The prompts are not included, but you can ask for them. If you do not want to use a program made with AI, do not use this one.

Small changes are often quick to make. If you miss something, [open an issue](https://github.com/Erlbon/epubredactor/issues).

### History of tag changes

**Tools > History…** can take back a Save or a Redact later, also after you closed the program. It writes the old text of a field back to the file.

History is off by default, and it records nothing while it is off. To switch it on:

1. Choose **Tools > Preferences…** and open the **History** page.
2. Tick **Keep a history of tag changes**.

What it does:

- It keeps the old and new text of each changed field. It does not keep covers.
- It keeps up to 50,000 changes, for up to 90 days.
- The record is `epubredactor_journal.jsonl`, next to the settings file.
- The command line follows the same setting. While it is off, `set`, `validate --fix` and `redact` record nothing.
- It follows a book that you rename or move in the program, with Redact, or on the command line.
- **File > Export Settings…** includes the setting. When you import a file that has it on, recording starts, unless you untick that part.

> **Warning:** Think before you click **Delete History…** on the same page. The record goes to the Recycle Bin. After that, **Tools > History…** cannot restore older changes.

### Help

The full guide is on [GitHub](https://github.com/Erlbon/epubredactor#readme).

Pubocyno, August 2026
