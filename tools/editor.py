"""Build the browser editor index and merge approved corrections into the JSON master."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

import dictionary
from dictionary_json import encode_page, page_paths, read_page


def fields(entry):
    """Yield field IDs, display metadata, and the JSON values they point to."""
    for index, form in enumerate(entry["forms"], 1):
        if "text" in form:
            yield "headword.{}".format(index), "Syriac headword {}".format(index), "syr", form, "text"
    gloss = entry["gloss"]
    for index, segment in enumerate(gloss):
        if isinstance(segment, str) and segment.strip():
            yield "body.{}".format(index), "Malayalam gloss", "ml", gloss, index
        if isinstance(segment, dict) and "syr" in segment:
            yield "foreign.{}".format(index), "Inline Syriac", "syr", segment, "syr"
        if isinstance(segment, dict) and "printed" in segment:
            label = "Expansion of “{}”".format(segment["printed"])
            yield "expansion.{}".format(index), label, "ml", segment, "expanded"


def version(entry):
    payload = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_index(path, revision):
    dictionary.load_entries()
    editable = {}
    for filename in page_paths(dictionary.PAGES):
        for entry in read_page(filename)["content"]:
            if "id" not in entry:
                continue
            editable[entry["id"]] = {
                "version": version(entry),
                "page": filename.stem,
                "fields": [
                    {"key": key, "label": label, "lang": lang, "value": values[slot]}
                    for key, label, lang, values, slot in fields(entry)
                ],
            }
    atomic_write(path, json.dumps({"revision": revision, "entries": editable}, ensure_ascii=False).encode("utf-8"))


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary = Path(temp.name)
        try:
            temp.write(content)
            temp.close()
            if path.exists():
                temporary.chmod(path.stat().st_mode & 0o777)
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()


def apply_batch(path):
    batch = json.loads(path.read_text(encoding="utf-8"))
    if batch["schema"] != 1 or not isinstance(batch["edits"], list) or not batch["edits"]:
        raise ValueError("expected a nonempty version 1 correction batch")
    pending = {}
    for edit in batch["edits"]:
        entry_id = edit["entry"]
        if entry_id in pending:
            raise ValueError("duplicate correction for {}".format(entry_id))
        pending[entry_id] = edit

    replacements = {}
    for filename in page_paths(dictionary.PAGES):
        page = read_page(filename)
        for entry in page["content"]:
            entry_id = entry.get("id")
            if entry_id not in pending:
                continue
            edit = pending.pop(entry_id)
            if version(entry) != edit["version"]:
                raise ValueError("{} changed in JSON since the correction started".format(entry_id))
            slots = {key: (values, slot) for key, _, _, values, slot in fields(entry)}
            updates = edit["values"]
            if not isinstance(updates, dict) or not updates or updates.keys() - slots.keys():
                raise ValueError("{} contains unknown fields or no changes".format(entry_id))
            for key, value in updates.items():
                if not isinstance(value, str) or (value and not dictionary.checked_text(value.strip())):
                    raise ValueError("{} contains invalid Unicode text".format(entry_id))
                values, slot = slots[key]
                values[slot] = value
            replacements[filename] = page

    if pending:
        raise ValueError("unknown JSON entries: {}".format(", ".join(pending)))
    dictionary.load_entries(replacements)
    for filename, page in replacements.items():
        atomic_write(filename, encode_page(page))
    print("Applied {} corrections to {} JSON files".format(len(batch["edits"]), len(replacements)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    build = commands.add_parser("build-index")
    build.add_argument("output", type=Path)
    build.add_argument("revision")
    apply = commands.add_parser("apply")
    apply.add_argument("batch", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build-index":
            build_index(args.output, args.revision)
        elif args.command == "apply":
            apply_batch(args.batch)
        else:
            parser.error("select build-index or apply")
    except (OSError, TypeError, ValueError, KeyError) as exc:
        parser.exit(1, "{}\n".format(exc))


if __name__ == "__main__":
    main()
