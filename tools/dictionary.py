"""Validate the transcription and export UTF-8 JSON with Syriac search keys."""

import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "transcription"
TEI = DATA / "tei"
REVIEW = ROOT / "review"
LAST_PAGE = 347
GAP = "⟦…⟧"
BIDI_CONTROLS = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
NS = {"t": "http://www.tei-c.org/ns/1.0"}
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
PAGE_NAME = re.compile(r"p(\d{3})-(left|right)")
LETTER_TAG = f"{{{NS['t']}}}milestone"
ENTRY_TAG = f"{{{NS['t']}}}entryFree"
SYRIAC_LETTERS = frozenset("ܐܒܓܕܗܘܙܚܛܝܟܠܡܢܣܥܦܨܩܪܫܬ")


def checked_text(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == unicodedata.normalize("NFC", value)
        and not BIDI_CONTROLS.intersection(value)
        and "\ufffd" not in value
    )


def source_position(location):
    page = location["pdf_page"]
    if type(page) is not int or not 1 <= page <= LAST_PAGE:
        raise ValueError(f"invalid PDF page {page!r}")
    sides = ("left", "right")
    return page, sides.index(location["spread_side"]), sides.index(location["column"])


def search_key(headword):
    """Ignore combining marks for search, keeping the original display form."""
    return "".join(
        c for c in unicodedata.normalize("NFD", headword)
        if not unicodedata.category(c).startswith("M")
    )


def read_location(reference, path):
    filename, column = reference.split("#", 1)
    match = PAGE_NAME.fullmatch(Path(filename).stem if filename else path.stem)
    if match is None:
        raise ValueError(f"invalid source location {reference!r}")
    return {"pdf_page": int(match[1]), "spread_side": match[2], "column": column}


def transcription_text(node, *, expand=False):
    parts = [node.text or ""]
    for child in node:
        if child.tag == f"{{{NS['t']}}}gap":
            parts.append(GAP)
        elif child.tag == f"{{{NS['t']}}}choice":
            abbreviation = child.find("t:abbr", NS)
            expansion = child.find("t:expan", NS)
            if abbreviation is None or expansion is None:
                raise ValueError("each abbreviation choice requires abbr and expan")
            parts.append(transcription_text(expansion if expand else abbreviation))
        else:
            parts.append(transcription_text(child, expand=expand))
        parts.append(child.tail or "")
    return "".join(parts)


def read_tei():
    pages = []
    letter = None
    for path in sorted(TEI.glob("p[0-9][0-9][0-9]-*.xml")):
        scan_sections = [letter] if letter else []
        root = ET.parse(path).getroot()
        division = root.find("t:text/t:body/t:div", NS)
        if division is None:
            raise ValueError(f"{path.name}: missing dictionary page")
        location = read_location("#left", path)
        page = {
            "id": path.stem,
            "number": int(division.attrib["n"]),
            "pdf_page": location["pdf_page"],
            "spread_side": location["spread_side"],
            "letters": [],
            "entries": [],
        }
        for position, node in enumerate(division):
            if node.tag == LETTER_TAG and node.get("unit") == "letter":
                letter = node.get("n")
                if letter not in SYRIAC_LETTERS:
                    raise ValueError(f"{path.name}: invalid dictionary section {letter!r}")
                if position == 0 or division[position - 1].tag == f"{{{NS['t']}}}pb":
                    scan_sections.clear()
                if letter not in scan_sections:
                    scan_sections.append(letter)
            if node.tag != ENTRY_TAG:
                continue
            if letter and letter not in page["letters"]:
                page["letters"].append(letter)
            source = {"column_row": int(node.attrib["n"]), **read_location(node.attrib["facs"], path)}
            continuation = node.find("t:ref[@type='continuation']", NS)
            if continuation is not None:
                source["ends_at"] = read_location(continuation.attrib["target"], path)
            body = node.find("t:dictScrap", NS)
            if body is None:
                raise ValueError(f"{path.name}: entry has no transcription text")
            status = node.attrib["ana"]
            page["entries"].append({
                "id": node.attrib[XML_ID],
                "letter": letter,
                "source": source,
                "headwords": [orth.text for orth in node.findall("t:form/t:orth", NS)],
                "text": transcription_text(body),
                "expanded_text": transcription_text(body, expand=True),
                "status": status[1:] if status.startswith("#") else status,
                "notes": [transcription_text(note) for note in node.findall("t:note", NS)],
            })
        if not page["entries"]:
            page["letters"] = scan_sections
        pages.append(page)
    return pages


def load_entries():
    pages = read_tei()
    entries = []
    seen = set()
    previous = (0, 0, 0)
    page_numbers = set()
    for page in pages:
        if page["number"] in page_numbers:
            raise ValueError(f"duplicate printed page {page['number']}")
        page_numbers.add(page["number"])
        rows = {"left": 0, "right": 0}
        for entry in page["entries"]:
            entry_id = entry["id"]
            try:
                prefix = f"p{page['pdf_page']:03d}"
                if not re.fullmatch(rf"{prefix}(?:-{page['spread_side'][0]})?-[0-9]{{3,}}", entry_id) or entry_id in seen:
                    raise ValueError("invalid or duplicate ID")
                source = entry["source"]
                start = source_position(source)
                if source["pdf_page"] != page["pdf_page"] or source["spread_side"] != page["spread_side"] or start < previous:
                    raise ValueError("source is out of order or belongs to another file")
                rows[source["column"]] += 1
                if source["column_row"] != rows[source["column"]]:
                    raise ValueError("column rows are out of sequence")
                if "ends_at" in source and source_position(source["ends_at"]) <= start:
                    raise ValueError("continuation must follow the starting column")
                headwords, body, notes = entry["headwords"], entry["text"], entry["notes"]
                if not isinstance(headwords, list) or any(
                    not checked_text(word)
                    or not any("SYRIAC LETTER" in unicodedata.name(c, "") for c in word)
                    for word in headwords
                ):
                    raise ValueError("each headword must be NFC text containing Syriac letters")
                if not checked_text(body) or not checked_text(entry["expanded_text"]):
                    raise ValueError("entry text must be nonempty NFC Unicode")
                if not isinstance(notes, list) or any(not checked_text(note) for note in notes):
                    raise ValueError("notes must be a list of NFC strings")
                if entry["status"] not in ("draft", "reviewed"):
                    raise ValueError("status must be draft or reviewed")
                if not headwords or GAP in body:
                    if entry["status"] != "draft" or not notes:
                        raise ValueError("transcription gaps require draft status and a note")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{page['id']}, {entry_id}: {exc}") from exc
            previous = start
            seen.add(entry_id)
            entries.append(entry)
    if not entries:
        raise ValueError(f"no entries found in {TEI}")
    return entries, pages


def write_review_data(entries, pages, github_repo):
    for page in pages:
        if not (REVIEW / "scans" / f"{page['id']}.webp").is_file():
            raise ValueError(f"missing scan for {page['id']}")
        page["transcribed"] = bool(page["entries"])
        continuations = []
        for entry in entries:
            source = entry["source"]
            end = source.get("ends_at", {})
            if (
                end.get("pdf_page") == page["pdf_page"]
                and end.get("spread_side") == page["spread_side"]
                and (end["pdf_page"], end["spread_side"]) != (source["pdf_page"], source["spread_side"])
            ):
                continuations.append({**entry, "continued": True})
                if entry["letter"] and entry["letter"] not in page["letters"]:
                    page["letters"].insert(0, entry["letter"])
        page["entries"] = continuations + page["entries"]
    payload = json.dumps(
        {"pages": pages, "github_repository": github_repo},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    (REVIEW / "data.js").write_text(f"window.DICTIONARY_REVIEW={payload};\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "export", "build-review"))
    parser.add_argument("--reviewed-only", action="store_true", help="export reviewed entries only")
    parser.add_argument("--github-repo", help="owner/repository for the viewer's GitHub issue drafts")
    args = parser.parse_args()
    if args.reviewed_only and args.action != "export":
        parser.error("--reviewed-only applies to export")
    if args.github_repo and (
        args.action != "build-review" or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", args.github_repo)
    ):
        parser.error("--github-repo requires build-review and an owner/repository value")
    try:
        entries, pages = load_entries()
        if args.action == "build-review":
            write_review_data(entries, pages, args.github_repo)
            print(f"Built the review data for {len(pages)} printed pages")
            return
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        sys.exit(str(exc))

    reviewed = sum(entry["status"] == "reviewed" for entry in entries)
    if args.action == "check":
        print(f"{len(entries)} entries validated ({len(entries) - reviewed} draft, {reviewed} reviewed)")
        return

    export = [
        {**entry, "unpointed_headwords": list(dict.fromkeys(map(search_key, entry["headwords"])))}
        for entry in entries
        if not args.reviewed_only or entry["status"] == "reviewed"
    ]
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump({"schema_version": 1, "entries": export}, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
