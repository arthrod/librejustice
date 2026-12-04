"""Retain original note markup when every reference is printed with strikeout."""
from xml.etree import ElementTree

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def struck_notes(body, notes, kind):
    references = {}
    marked = set()
    for run in body.iter(WORD + "r"):
        struck = any(
            mark.get(WORD + "val", "true").lower() not in {"0", "false", "off"}
            for tag in ("strike", "dstrike")
            for mark in run.findall(WORD + "rPr/" + WORD + tag)
        )
        for anchor in run.findall(WORD + kind + "Reference"):
            if struck:
                marked.add(anchor)
    for anchor in body.iter(WORD + kind + "Reference"):
        references.setdefault(anchor.get(WORD + "id"), []).append(anchor in marked)
    results = {}
    for note in notes:
        identifier = note.get(WORD + "id")
        anchors = references.get(identifier)
        if anchors and all(anchors):
            results[identifier] = {
                "kind": kind, "id": identifier, "reference_format": "strikethrough",
                "source_xml": ElementTree.tostring(note, encoding="unicode"),
            }
    return results
