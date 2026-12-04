from overlay.ingest.parsers.sp_estadual.gazette_layout import separated_text


def test_images_inside_signed_column_or_unaccounted_images_withhold_text():
    boxes = '<doc><page width="500" height="800"><line xMin="40" yMin="40" xMax="180" yMax="52"><word>begin</word></line><line xMin="40" yMin="58" xMax="180" yMax="70"><word>end</word></line></page></doc>'
    def extract(x, count=1):
        pictures = f'<pdf><page width="500" height="800"><image left="{x}" top="53" width="40" height="5"/></page></pdf>'
        return separated_text(boxes, pictures, {}, lambda text, _: text, count)
    assert extract(300) == "begin\nend"
    assert extract(60) is None
    assert extract(300, count=2) is None
