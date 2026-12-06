import hashlib
import unittest
from pathlib import Path

from overlay.ci.q1_compare_text import compare_body


URL = "https://www.al.sp.gov.br/repositorio/legislacao/lei/1998/lei-10177-30.12.1998.html"
ARTICLE = "Artigo 1º - Fica estabelecido o prazo de cinco dias."
HTML = (
    "<html><body><a href='/norma/7505'>Ficha informativa</a>"
    "<h1>LEI Nº 10.177, DE 30 DE DEZEMBRO DE 1998</h1>"
    f"<p>{ARTICLE}</p></body></html>"
).encode()
DOC = dict(id="urn:jl:sp_estadual:lei:1998-12-30;10177", id_norma="7505",
           doc_type="lei", number="10177", date="1998-12-30", text=ARTICLE,
           availability="full_text")


def compare(doc=DOC, body=HTML):
    return compare_body(doc, body, url=URL, content_type="text/html; charset=utf-8")


class FreshComparisonTests(unittest.TestCase):
    def test_normalization_preserves_legal_wording(self):
        self.assertEqual(compare({**DOC, "text": ARTICLE.replace("cinco dias", "cinco\n dias")})["status"], "match")
        changed = compare({**DOC, "text": ARTICLE.replace("cinco", "seis"),
                           "capture": {"sha256": hashlib.sha256(HTML).hexdigest()}})
        self.assertEqual(changed["status"], "mismatch")
        self.assertEqual(changed["reason"], "same_capture_different_extraction")
        self.assertIn("seis", changed["triage"]["frozen_context"])
        self.assertIn("cinco", changed["triage"]["fresh_context"])
        self.assertEqual(changed["fresh_text"], ARTICLE)

    def test_wrong_identity_empty_page_and_unfetched_annex(self):
        for body in (HTML.replace(b"7505", b"7506"), HTML[:100],
                     HTML.replace(b"</p>", b"<a href='anexo.pdf'>Anexo</a></p>"),
                     HTML.replace(ARTICLE.encode(), b"Pagina nao encontrada")):
            with self.subTest(body=body):
                self.assertEqual(compare(body=body)["status"], "missing_fresh_text")

    def test_metadata_summary_never_counts_as_frozen_text(self):
        result = compare({**DOC, "availability": "metadata_only", "text": "Ementa sem texto"})
        self.assertEqual(result["status"], "missing_frozen_text")
        self.assertEqual(result["fresh_text"], ARTICLE)

    def test_independent_archived_publisher_html(self):
        fixture = Path(__file__).resolve().parents[2] / "fixtures/raw/sp_estadual/eval-10177.html"
        result = compare(body=fixture.read_bytes())
        self.assertEqual(result["status"], "mismatch")
        self.assertIn("Artigo 94", result["fresh_text"])
        self.assertNotIn("Ficha informativa", result["fresh_text"])

    def test_matching_ficha_cannot_override_contradictory_act_type(self):
        result = compare(body=HTML.replace(b"LEI N", b"DECRETO N"))
        self.assertEqual(result["status"], "missing_fresh_text")

    def test_ficha_page_with_abstract_is_not_the_act(self):
        result = compare_body(DOC, HTML, url="https://www.al.sp.gov.br/norma/7505",
                              content_type="text/html")
        self.assertEqual(result["status"], "missing_fresh_text")

    def test_missing_previously_attached_text_is_not_a_full_text_match(self):
        doc = {**DOC, "attachment_captures": [{"url": "https://www.al.sp.gov.br/x.pdf"}]}
        result = compare(doc)
        self.assertEqual(result["status"], "missing_fresh_text")
        self.assertEqual(result["reason"], "fresh_attachment_text_unverified")

    def test_provenance_identifies_version_change(self):
        doc = {**DOC, "capture": {"role": "consolidated_text", "sha256": "0" * 64},
               "text": ARTICLE.replace("cinco", "seis")}
        result = compare(doc)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["reason"], "different_capture_and_role_labels")
        self.assertEqual(result["fresh_capture_role"], "original_text")

    def test_inventory_suffix_verifies_shortened_frozen_number(self):
        source = HTML.replace(b"<a href='/norma/7505'>Ficha informativa</a>", b"")
        source = source.replace(b"10.177,", b"10.177-A,")
        result = compare_body(DOC, source, url=URL, content_type="text/html",
                              catalogue={"number": "10177", "complement": "A", "ementa": ""})
        self.assertEqual(result["status"], "match")
        result = compare_body(DOC, source.replace(b"10.177-A", b"10.177-B"), url=URL,
                              content_type="text/html", catalogue={"number": "10177", "complement": "A"})
        self.assertEqual(result["status"], "missing_fresh_text")

    def test_frozen_full_text_cannot_make_a_publisher_abstract_comparable(self):
        abstract = "Fica autorizada a abertura de um crédito de cinco mil reais."
        source = HTML.replace(ARTICLE.encode(), abstract.encode())
        result = compare_body({**DOC, "text": abstract}, source, url=URL, content_type="text/html",
                              catalogue={"ementa": abstract})
        self.assertEqual(result["status"], "missing_fresh_text")

    def test_stricken_provision_is_triaged_without_changing_the_result(self):
        source = HTML.replace(b"<p>", b"<p><del>Artigo 7 - Prazo de dois anos.</del></p><p>")
        doc = {**DOC, "text": "Artigo 7 - Prazo de dois anos.\n" + ARTICLE}
        report = compare(doc, source)
        self.assertEqual(report["status"], "mismatch")
        self.assertEqual(report["triage"]["classification"], "frozen_includes_publisher_deletions")

    def test_zero_with_complement_is_an_unnumbered_instrument(self):
        doc = {**DOC, "number": "0"}
        source = HTML.replace("LEI Nº 10.177,".encode(), b"LEI")
        result = compare_body(doc, source, url=URL, content_type="text/html",
                              catalogue={"number": "0", "complement": "C"})
        self.assertEqual(result["status"], "match")

    def test_alesp_repealed_original_and_compilation_have_distinct_scopes(self):
        # Structure and wording from resolution 192/1955, ALESP ficha 31067.
        url = "https://www.al.sp.gov.br/repositorio/legislacao/resolucao.alesp/1955/resolucao.alesp-192-31.01.1955.html"
        base = url.rsplit("/", 1)[1]
        note = "- Revogada pela Resolução nº 202, de 26/07/1956."
        abstract = "Fica afeto à Comissão de Educação e Cultura a elaboração de proposições"
        article = "Artigo 2° - Os projetos de lei de iniciativa do Governador do Estado serão apreciados englobadamente pela Comissão."
        primary = f"""<html><body><a href="/norma/31067">Ficha informativa</a>
          <a href="compilacao-{base}">Texto compilado</a>
          <h1>RESOLUÇÃO - ALESP Nº 192, DE 31 DE JANEIRO DE 1955</h1>
          <h3>{abstract}</h3><p><strike>{article}</strike></p><p>{note}</p></body></html>"""
        doc = dict(id="urn:jl:sp_estadual:resolucao.alesp:1955-01-31;192", id_norma="31067",
                   doc_type="resolucao.da.alesp", number="192", date="1955-01-31", availability="full_text",
                   capture={"role": "original_text"}, text="\n".join([abstract, article, note]))
        result = compare_body(doc, primary.encode(), url=url, content_type="text/html",
                              catalogue={"ementa": abstract})
        self.assertEqual(result["status"], "match")
        self.assertEqual(result["reason"], "historical_documentary_text_equal")
        self.assertIn(article, result["fresh_text"])
        self.assertNotIn(article, result["alternate_text"])
        compilation = primary.replace(f"<strike>{article}</strike>", "")
        result = compare_body(doc, compilation.encode(), url=url.replace(base, "compilacao-" + base),
                              content_type="text/html", catalogue={"ementa": abstract})
        self.assertEqual(result["status"], "missing_fresh_text")

    def test_documentary_assembly_decision_without_articles(self):
        from overlay.ci.q1_compare_text import historical_provisions

        self.assertTrue(historical_provisions(
            "A Mesa da Assembléia Legislativa do Estado de São Paulo, no uso de suas atribuições,\n"
            "Resolve criar o Setor de Assessoria às Câmaras Municipais no referido Gabinete.\n"
            "a) JACOB PEDRO CAROLO, Presidente"))
        self.assertFalse(historical_provisions("Artigo 1º\nRevogado pelo ato posterior."))

    def test_editorial_judicial_notes_do_not_make_a_repeal_stub_an_act(self):
        from overlay.ci.q1_compare_text import edition_views

        # ALESP Lei 10.398/1971 (ficha 28760): the publisher marked the
        # surviving STF and Senate notes as entire italicized paragraphs.
        court = "- Lei declarada inconstitucional pelo Supremo Tribunal Federal, nos autos da Representação nº 902, julgada em 13/02/1974."
        senate = "- Lei com execução suspensa, por inconstitucionalidade, pela Resolução do Senado Federal nº 62, de 16/10/1979."
        repeal = "- Revogada por Consolidação pela Lei nº 12.498, de 26/12/2006."
        operative = "Artigo 1º - A decisão do Supremo Tribunal Federal será comunicada aos professores."
        notes = [court, senate, repeal]
        for extra, notice_only in [("", True), (operative, False), (court, False)]:
            with self.subTest(extra=extra):
                text = "\n".join([*notes, extra])
                raw = ("<html><body>" + "".join(f"<p><em>{line}</em></p>" for line in notes)
                       + (f"<p>{extra}</p>" if extra else "") + "</body></html>").encode()
                if notice_only:
                    with self.assertRaisesRegex(ValueError, "publisher_repeal_notice_only"):
                        edition_views({"text": text}, raw, URL, "", "original_text", True)
                else:
                    self.assertEqual(edition_views({"text": text}, raw, URL, "", "original_text", True)["fresh_text"], text)

    def test_signed_single_article_in_divs_is_independent_of_catalogue_abstract(self):
        url = "https://www.al.sp.gov.br/repositorio/legislacao/decreto.legislativo/1971/decreto.legislativo-49-30.04.1971.html"
        title = "DECRETO LEGISLATIVO Nº 49, DE 30 DE ABRIL DE 1971"
        article = "Artigo único - É aprovada a indicação do Doutor Adolfo Mantovani para Prefeito da Estância Hidromineral de Águas de Lindóia."
        closing = "a) JACOB PEDRO CAROLO, Presidente"
        source = f"""<html><body><div>{title}</div><div>
            A MESA DA ASSEMBLÉIA LEGISLATIVA DO ESTADO DE SÃO PAULO, usando da atribuição que lhe confere o Regimento Interno, promulga o seguinte Decreto Legislativo:<br>
            {article}<br>Assembléia Legislativa do Estado de São Paulo, aos 30 de abril de 1971.<br>
            {closing}</div></body></html>"""
        doc = dict(id="urn:jl:sp_estadual:decreto.legislativo:1971-04-30;49", id_norma="48305",
                   doc_type="decreto.legislativo", number="49", date="1971-04-30",
                   availability="metadata_only", text="Águas de Lindóia (Município); Nomeação; Prefeito")
        result = compare_body(doc, source.encode(), url=url, content_type="text/html")
        self.assertEqual(result["status"], "missing_frozen_text")
        self.assertIn(article, result["fresh_text"])
        for broken in (source.replace(closing, ""), source.replace(title, title.replace("49", "48")),
                       source.replace(article, doc["text"])):
            self.assertEqual(compare_body(doc, broken.encode(), url=url, content_type="text/html")["status"],
                             "missing_fresh_text")

    def test_whole_act_judicial_invalidation_requires_editorial_proof(self):
        from overlay.ci.q1_compare_text import edition_views

        header = "(Lei declarada inconstitucional pelo STF, nos autos da ADI 3121)"
        decision = '- Lei declarada inconstitucional, com efeitos "ex tunc", pelo Tribunal de Justiça do Estado de São Paulo, em Ação Direta de Inconstitucionalidade.'
        body = f"<h1><i>{header}</i></h1><h3>Ementa</h3><p><em>{decision}</em></p>"
        text = f"{header}\nEmenta\n{decision}"
        with self.assertRaisesRegex(ValueError, "publisher_invalidation_notice_only"):
            edition_views({"text": text}, f"<html><body>{body}</body></html>".encode(), URL, "Ementa", None, True)
        for active in ("Artigo 1º - O tribunal dará ciência da decisão ao interessado.",
                       "- Artigo 1º declarado inconstitucional pelo Supremo Tribunal Federal."):
            html = f"<html><body>{body}<p>{active}</p></body></html>".encode()
            parsed = {"text": text + "\n" + active}
            self.assertEqual(edition_views(parsed, html, URL, "Ementa", None, True)["fresh_text"], parsed["text"])
