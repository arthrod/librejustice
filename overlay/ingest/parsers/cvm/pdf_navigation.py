"""Recognize plain PDF page-navigation links and preserve their printed endpoints."""
from math import isfinite


def internal_link(annotation, page_numbers, source_page):
    allowed = {"/A", "/BS", "/Border", "/F", "/H", "/Rect", "/StructParent", "/Subtype", "/Type"}
    if annotation.get("/Subtype") != "/Link" or set(annotation) - allowed:
        return None
    action = annotation.get("/A")
    if not action:
        return None
    action = action.get_object()
    if action.get("/S") != "/GoTo" or set(action) - {"/S", "/D", "/Type"}:
        return None
    target = action.get("/D")
    rect = annotation.get("/Rect")
    if not isinstance(target, list) or len(target) < 2 or not rect or len(rect) != 4:
        return None
    page = target[0]
    key = (getattr(page, "idnum", None), getattr(page, "generation", None))
    if key not in page_numbers:
        return None
    if str(target[1]) not in {"/XYZ", "/Fit", "/FitH", "/FitV", "/FitR", "/FitB", "/FitBH", "/FitBV"}:
        return None
    try:
        bounds = [float(value) for value in rect]
    except (ValueError, TypeError):
        return None
    if not all(isfinite(n) for n in bounds):
        return None
    return dict(page=source_page, rectangle=bounds, target_page=page_numbers[key],
                destination=[str(value) for value in target[1:]])
