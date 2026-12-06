from overlay.release.tests.native_activation import contains_fixture_article


def test_related_hits_cannot_confirm_a_published_generation():
    unrelated = {"source": "ba_estadual", "snippet": "Art. 1º madressilva da geração de teste."}
    wrong_source = {"source": "mg_estadual", "snippet": "Art. 1º manjericao da geração de teste."}
    expected = {"source": "ba_estadual", "snippet": "Art. 1º <mark>manjericao</mark> da geração de teste."}
    assert not contains_fixture_article([unrelated, wrong_source], "ba_estadual", "manjericao")
    assert contains_fixture_article([unrelated, expected], "ba_estadual", "manjericao")
