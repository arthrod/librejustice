"""Read a signed single-column gazette decision only outside printed image regions."""
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def separated_text(boxes, pictures, record, segment, image_count):
    page = ET.fromstring(boxes).findall(".//{*}page")
    image_page = ET.fromstring(pictures).findall(".//page")
    if len(page) != 1 or len(image_page) != 1:
        return None
    page, image_page = page[0], image_page[0]
    width, height = (float(page.get(dim)) for dim in ("width","height"))
    if any(abs(float(image_page.get(dim))-size) > 1 for dim, size in (("width",width),("height",height))):
        return None
    images = image_page.findall("image")
    if not images or len(images) != image_count:
        return None
    lines = []
    for line in page.findall(".//{*}line"):
        words = [w.text for w in line.findall("{*}word") if w.text]
        if words:
            lines.append((" ".join(words), tuple(float(line.get(k)) for k in ("xMin","yMin","xMax","yMax"))))
    entire = "\n".join(text for text, _ in lines)
    selected = segment(entire, record)
    if not selected or entire.count(selected) != 1:
        return None
    start = entire[:entire.index(selected)].count("\n")
    positions = [box for _, box in lines[start:start + len(selected.splitlines())]]
    left, top = min(b[0] for b in positions), min(b[1] for b in positions)
    right, bottom = max(b[2] for b in positions), max(b[3] for b in positions)
    if right-left > width * 0.55 or any(a[1] > b[1]+1 for a,b in zip(positions, positions[1:])):
        return None
    for item in images:
        x,y,w,h = (float(item.get(k)) for k in ("left","top","width","height"))
        if w <= 0 or h <= 0:
            return None
        if x-2 < right and x+w+2 > left and y-2 < bottom and y+h+2 > top:
            return None
    return selected


def extract(pdf, record, segment, image_count):
    with tempfile.TemporaryDirectory() as work:
        source = str(Path(pdf).resolve())
        boxes = subprocess.run(["pdftotext","-bbox-layout",source,"-"], capture_output=True, timeout=90)
        images = subprocess.run(["pdftohtml","-xml","-zoom","1","-stdout",source,str(Path(work)/"page")],
                                cwd=work, capture_output=True, timeout=90)
        if boxes.returncode or images.returncode:
            return None
        try:
            return separated_text(boxes.stdout, images.stdout, record, segment, image_count)
        except (ET.ParseError, ValueError, TypeError):
            return None
