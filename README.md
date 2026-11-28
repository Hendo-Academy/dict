# Syriac Malayalam Dictionary (1940)

Unicode transcription of the East Syriac–Malayalam dictionary by Kalappurackal Anthreyos Malpan. The title page identifies this edition as revised and enlarged by Mattayi Kathanar of Vadakkayil and printed at the Mar Thoma Sliha Press, Mangalapuzha, Alwaye, in 1940.

## Transcription progress

The PDF has 347 image pages, with many containing two printed pages. PDF page 10 pairs the abbreviations key on the left with the first dictionary page on the right. PDF page 339 contains the end of the dictionary and the beginning of the tables. PDF pages 340–347 contain tables.

The first five printed dictionary pages contain 166 transcribed entries, including three that have had a second reading. The batch starts on the right half of PDF page 10 and covers both halves of PDF pages 11 and 12. The preliminaries, abbreviations key, remaining dictionary pages, and tables are pending.

Run `python3 tools/dictionary.py build-review` and open [the review interface](./review/index.html) to compare the scan and transcription. Select a printed page, zoom the scan, or filter to a column or entries needing attention. Open **Your review** on an entry to add a correction or mark it checked. Notes are stored in that browser when local storage is available. **Download review notes** saves them as a JSON file keyed by entry ID that a reviewer can send to the editor.

Build with `--github-repo OWNER/REPOSITORY` to enable **Draft a GitHub issue** on each entry. Reviewers with access to the repository can check the prefilled issue and submit it. Each issue includes the entry ID and scan location.

## Invite-only web hosting

The built `review/` directory is a static site. On a cPanel host, enable HTTPS and Directory Privacy on the entire destination directory, including its scans and generated data. Create a separate directory login for each reviewer. Upload the built viewer there once access protection is enabled. Check in a signed-out browser that both the home page and a direct scan URL ask for authentication. [cPanel Directory Privacy](https://docs.cpanel.net/cpanel/files/directory-privacy/)

The master transcription and build tool can live in a private GitHub repository. The full source PDF and local OCR installation are excluded from Git. The viewer uses the five corresponding scan crops.

## Recording an entry

- The master files are UTF-8 TEI XML in [transcription/tei](./transcription/tei), one file per printed page. File names identify the one-based PDF page and the physical side of the spread. The earlier JSON pilot is a snapshot.
- Keep entries in reading order with stable `xml:id` values such as `p010-001`. Use the entry's `facs` pointer for its starting column and a `ref` of type `continuation` for a later column or page.
- Store printed headword variants in individual `form` elements. Keep the printed gloss, abbreviations, inline examples, and punctuation in `dictScrap`, with inline Syriac in `foreign xml:lang="syr"`. Preserve visible marks in Unicode logical order and encode in NFC. Join words split by line wrapping. [Unicode Syriac chart](https://www.unicode.org/charts/PDF/U0700.pdf)
- Use `gap` for an unread headword or untranscribed passage, and an editorial `note` for the question or location. The viewer displays a gap as `⟦…⟧`. Use `ana="#reviewed"` after a second reading resolves gaps and checks the text and pointing against the scan.

## Using the data on a website

```sh
python3 tools/dictionary.py check
python3 tools/dictionary.py build-review
python3 tools/dictionary.py export > dictionary.json
python3 tools/dictionary.py export --reviewed-only > dictionary-reviewed.json
```

The export retains the original Unicode text, source locations, and review status. It adds `unpointed_headwords` for searches that omit vowels and other combining marks. Pointed searches can use `headwords` directly. Homographs remain separate entries with distinct IDs.

In HTML, use `lang="syr" dir="rtl"` with an East Syriac font for headwords and isolate inline Syriac in `<bdi lang="syr" dir="rtl">` within Malayalam text. Use `lang="ml"` for Malayalam. A facsimile link can append `#page=10` to the PDF URL using the entry’s `source.pdf_page`.

## Local OCR

Tesseract 5.5.0 is available on this machine. The project’s `ocr/tessdata/` directory contains the official Malayalam (`mal`) and Syriac (`syr`) LSTM models and a copy of the installed English model, which the Malayalam model also loads. [Official models and license](https://github.com/tesseract-ocr/tessdata_best)

Run these commands from the project folder. The example reads a crop of the first dictionary column on PDF page 10 and sends the draft text to the terminal. For text files, replace `stdout` with an output path without the `.txt` suffix.

```sh
tesseract --list-langs --tessdata-dir ocr/tessdata
OMP_THREAD_LIMIT=1 tesseract ocr/sample/p010-left.png stdout \
  --tessdata-dir ocr/tessdata -l mal --oem 1 --psm 6
```

Use one column image per run. The example was rendered at 350 dpi, converted to grayscale, and padded with white. Use `-l mal+syr` to try mixed recognition on a column or `-l syr --psm 8` with `--oem 1` on the crop of a single headword.

The raw samples in `ocr/sample/` show the Malayalam, Syriac, and mixed runs on the same crop. On this column, the Malayalam output captured portions of the definitions and introduced spelling, punctuation, and script errors. Each of the four checked Syriac headword forms differed from its transcription in both mixed-column OCR and isolated-headword OCR. Use Malayalam OCR as a draft to check against the scan and transcribe Syriac headwords from the image.
