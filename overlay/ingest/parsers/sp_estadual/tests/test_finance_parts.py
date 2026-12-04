from overlay.ingest.parsers.sp_estadual.finance_parts import volume_set


def test_annexes_stay_with_the_named_ppa_in_printed_order():
    page = b"""<a href="/decree.pdf">Decreto anterior</a>
        <a href="/law.pdf">Lei n. 16.082/2015 - Institui o PPA 2016-2019</a>
        <a href="/first.pdf">Anexo I</a><a href="/second.pdf">Anexo II</a>
        <a href="/later.pdf">Decreto posterior</a><a href="/other.pdf">Anexo I</a>"""
    root = "https://portal.fazenda.sp.gov.br"
    assert volume_set(page, root + "/page", "16082", "2015") == (
        root + "/law.pdf", [root + "/first.pdf", root + "/second.pdf"])
    assert volume_set(page, root + "/page", "16083", "2015") is None


def test_unverified_annex_does_not_disappear_from_bundle():
    page = b"""<a href="/law.pdf">Lei n. 16.082/2015 - Institui o PPA 2016-2019</a>
        <a href="/one.pdf">Anexo I</a><a href="https://other.example/a.pdf">Anexo II</a>"""
    assert volume_set(page, "https://portal.fazenda.sp.gov.br/page", "16082", "2015") is None
