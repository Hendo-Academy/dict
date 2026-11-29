"""Read the dictionary's JSON master files and convert between JSON and TEI."""

import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

XML_NS = "{http://www.w3.org/XML/1998/namespace}"
TEI_NS = "http://www.tei-c.org/ns/1.0"
T = "{" + TEI_NS + "}"
PAGE_NAME = re.compile(r"p(\d{3})-(left|right)")
GAP = "⟦…⟧"


def source_position(reference, page_id):
    filename, column = reference.split("#", 1)
    match = PAGE_NAME.fullmatch(Path(filename).stem if filename else page_id)
    if not match:
        raise ValueError("invalid source location {!r}".format(reference))
    return {"pdf_page": int(match[1]), "spread_side": match[2], "column": column}


def gloss_text(gloss, expand=False):
    values = []
    for segment in gloss:
        if isinstance(segment, str):
            values.append(segment)
        elif "syr" in segment:
            values.append(segment["syr"])
        elif "printed" in segment:
            values.append(segment["expanded" if expand else "printed"])
        elif "gap" in segment:
            values.append(GAP)
        else:
            raise ValueError("unknown gloss segment {!r}".format(segment))
    return "".join(values)


def page_paths(directory):
    return sorted(directory.glob("p[0-9][0-9][0-9]-*.json"))


def read_page(path):
    page = json.loads(path.read_text(encoding="utf-8"))
    match = PAGE_NAME.fullmatch(path.stem)
    if (page["schema"] != 1 or page["id"] != path.stem or not match
            or page["pdf_page"] != int(match[1]) or page["spread_side"] != match[2]):
        raise ValueError("{} has inconsistent page metadata".format(path))
    return page


def viewer_pages(pages):
    result = []
    letter = None
    for raw in pages:
        scan_sections = [letter] if letter else []
        page = {key: raw[key] for key in ("id", "number", "pdf_page", "spread_side")}
        page.update(letters=[], entries=[])
        column = None
        for index, item in enumerate(raw["content"]):
            if "letter" in item:
                letter = item["letter"]
                if index == 0:
                    scan_sections.clear()
                if letter not in scan_sections:
                    scan_sections.append(letter)
                continue
            if "id" not in item:
                column = item["column"]
                if column not in ("left", "right"):
                    raise ValueError("invalid column marker for {}".format(raw["id"]))
                continue
            start = {"column_row": item["row"], "pdf_page": raw["pdf_page"],
                     "spread_side": raw["spread_side"], "column": column}
            if "continuation" in item:
                start["ends_at"] = source_position(item["continuation"], raw["id"])
            if letter and letter not in page["letters"]:
                page["letters"].append(letter)
            page["entries"].append({
                "id": item["id"], "letter": letter, "source": start,
                "headwords": [form["text"] for form in item["forms"] if "text" in form],
                "text": gloss_text(item["gloss"]),
                "expanded_text": gloss_text(item["gloss"], expand=True),
                "status": item["status"], "notes": item["notes"],
            })
        if not page["entries"]:
            page["letters"] = scan_sections
        result.append(page)
    return result


def import_tei(path):
    root = ET.parse(path).getroot()
    division = root.find("./{0}text/{0}body/{0}div".format(T))
    surface = root.find("./{0}facsimile/{0}surface".format(T))
    page = {"schema": 1, "id": root.attrib[XML_NS + "id"], "number": int(division.attrib["n"]),
            "pdf_page": int(surface.attrib["n"]), "spread_side": surface.attrib["type"],
            "content": []}
    for node in division:
        if node.tag == T + "pb":
            continue
        if node.tag == T + "cb":
            page["content"].append({"column": node.attrib["n"]})
            continue
        if node.tag == T + "milestone" and node.attrib["unit"] == "letter":
            page["content"].append({"letter": node.attrib["n"]})
            continue
        if node.tag != T + "entryFree":
            raise ValueError("unknown TEI page element {}".format(node.tag))
        body = node.find(T + "dictScrap")
        gloss = [body.text] if body.text else []
        for part in body:
            if part.tag == T + "choice":
                gloss.append({"printed": part.findtext(T + "abbr"), "expanded": part.findtext(T + "expan")})
            elif part.tag == T + "foreign" and part.attrib[XML_NS + "lang"] == "syr":
                gloss.append({"syr": part.text})
            elif part.tag == T + "gap":
                gloss.append({"gap": part.attrib["reason"]})
            else:
                raise ValueError("unknown TEI gloss element {}".format(part.tag))
            if part.tail:
                gloss.append(part.tail)
        forms = []
        for form in node.findall(T + "form"):
            gap = form.find(T + "gap")
            if gap is None:
                forms.append({"type": form.attrib["type"], "text": form.findtext(T + "orth")})
            else:
                forms.append({"type": form.attrib["type"], "gap": gap.attrib["reason"]})
        status = node.attrib["ana"]
        entry = {"id": node.attrib[XML_NS + "id"], "row": int(node.attrib["n"]),
                 "status": status[1:] if status.startswith("#") else status,
                 "forms": forms, "gloss": gloss, "notes": [note.text for note in node.findall(T + "note")]}
        ref = node.find(T + "ref")
        if ref is not None:
            entry["continuation"] = ref.attrib["target"]
        page["content"].append(entry)
    return page


def encode_page(page):
    return (json.dumps(page, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def append_xml(parent, tag, attributes=None, value=None):
    node = ET.SubElement(parent, T + tag, attributes or {})
    node.text = value
    return node


def export_tei(page):
    """Rebuild TEI dictionary markup with the edition's standard source metadata."""
    ET.register_namespace("", TEI_NS)
    number, page_id = str(page["number"]), page["id"]
    pdf_page, side = str(page["pdf_page"]), page["spread_side"]
    author, title = "Kalappurackal Anthreyos Malpan", "Syriac Malayalam Dictionary"
    root = ET.Element(T + "TEI", {XML_NS + "id": page_id})
    header = append_xml(root, "teiHeader")
    file_desc = append_xml(header, "fileDesc")
    titles = append_xml(file_desc, "titleStmt")
    append_xml(titles, "title", value=title + " (1940), printed page " + number)
    append_xml(titles, "author", value=author)
    publication = append_xml(file_desc, "publicationStmt")
    append_xml(publication, "p", value="Working transcription for collation with the facsimile.")
    source = append_xml(file_desc, "sourceDesc")
    bibl = append_xml(source, "bibl")
    append_xml(bibl, "title", value=title)
    append_xml(bibl, "author", value=author)
    append_xml(bibl, "date", {"when": "1940"}, "1940")
    append_xml(bibl, "ref", {"target": "../../Syriac_Malayalam_Dictionary_1940.pdf#page=" + pdf_page},
               "PDF page {}, {} half".format(pdf_page, side))
    encoding = append_xml(header, "encodingDesc")
    classification = append_xml(encoding, "classDecl")
    taxonomy = append_xml(classification, "taxonomy", {XML_NS + "id": "review-state"})
    for key, description in (
        ("draft", "First-pass transcription awaiting review."),
        ("reviewed", "Second reading checked against the scan."),
    ):
        category = append_xml(taxonomy, "category", {XML_NS + "id": key})
        append_xml(category, "catDesc", value=description)
    facsimile = append_xml(root, "facsimile")
    surface = append_xml(facsimile, "surface", {XML_NS + "id": "scan", "n": pdf_page, "type": side})
    append_xml(surface, "graphic", {"url": "../../review/scans/" + page_id + ".webp"})
    for column in ("left", "right"):
        append_xml(surface, "zone", {XML_NS + "id": column, "type": "column"})

    text = append_xml(root, "text")
    body = append_xml(text, "body")
    division = append_xml(body, "div", {"type": "dictionary", "n": number})
    append_xml(division, "pb", {"n": number, "facs": "#scan"})
    for item in page["content"]:
        if "letter" in item:
            append_xml(division, "milestone", {"unit": "letter", "n": item["letter"]})
            continue
        if "id" not in item:
            column = item["column"]
            append_xml(division, "cb", {"n": column, "facs": "#" + column})
            continue
        entry = append_xml(division, "entryFree", {XML_NS + "id": item["id"], "n": str(item["row"]),
                                                   "facs": "#" + column, "ana": "#" + item["status"]})
        for form in item["forms"]:
            node = append_xml(entry, "form", {"type": form["type"]})
            if "text" in form:
                append_xml(node, "orth", {XML_NS + "lang": "syr"}, form["text"])
            else:
                append_xml(node, "gap", {"reason": form["gap"]})
        gloss = append_xml(entry, "dictScrap", {XML_NS + "lang": "ml"})
        for segment in item["gloss"]:
            if isinstance(segment, str):
                if len(gloss):
                    gloss[-1].tail = (gloss[-1].tail or "") + segment
                else:
                    gloss.text = (gloss.text or "") + segment
            elif "syr" in segment:
                append_xml(gloss, "foreign", {XML_NS + "lang": "syr"}, segment["syr"])
            elif "gap" in segment:
                append_xml(gloss, "gap", {"reason": segment["gap"]})
            else:
                choice = append_xml(gloss, "choice")
                append_xml(choice, "abbr", value=segment["printed"])
                append_xml(choice, "expan", value=segment["expanded"])
        for note in item["notes"]:
            append_xml(entry, "note", {"type": "editorial"}, note)
        if "continuation" in item:
            append_xml(entry, "ref", {"type": "continuation", "target": item["continuation"]})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("from-tei", "to-tei"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.action == "from-tei":
        for path in sorted(args.source.glob("p[0-9][0-9][0-9]-*.xml")):
            (args.output / (path.stem + ".json")).write_bytes(encode_page(import_tei(path)))
    else:
        for path in page_paths(args.source):
            (args.output / (path.stem + ".xml")).write_bytes(export_tei(read_page(path)))


if __name__ == "__main__":
    main()
