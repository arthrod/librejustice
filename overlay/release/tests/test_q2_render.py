import tempfile
import unittest
from pathlib import Path

from overlay.release.q2_render import write_review


class ReviewSheets(unittest.TestCase):
    def test_parallel_evidence_and_separate_pending_checks(self):
        official = dict(doc_type="lei", numero="10", data="1940-01-02", dataDO="1940-01-03",
                        situacao="1", ementa="Exemplo & registro", urlFicha="https://www.al.sp.gov.br/norma/12")
        candidate = dict(status="unknown", date="1940-01-02", publication_date="1940-01-04",
                         availability="full_text", articles=[{"text": "Art. 1º - Texto <literal>."}],
                         source_url="javascript:alert(1)", source_situation="1",
                         status_evidence={"source_url": "https://www.al.sp.gov.br/norma/12",
                                          "capture": {"sha256": "abc", "retrieved_at": "2026-12-01"}})
        act = dict(id_norma="12", official=official, candidate=candidate, row_sha256="1234",
                   row_file="candidatos/12.jsonl", line=42, unresolved=[])
        second = dict(act, id_norma="13", candidate=None, row_sha256=None, row_file=None, line=None,
                      unresolved=["Linha candidata ausente."])
        third = dict(act, id_norma="14",
                     candidate=dict(candidate, status="in_force", status_evidence=None,
                                    official_body_capture={"url": "https://www.al.sp.gov.br/texto"},
                                    attachment_captures=[{"url": "https://www.al.sp.gov.br/anexo"}]),
                     attachment_files=["fontes/anexo.bin"], body_capture_file="fontes/texto.bin")
        binding = dict(snapshot="coleta", inventory_count=3, tier_a_count=2,
                       corpus_sha256="def", inventory_sha256="ghi", source_url="https://example.org/xml",
                       sampling_method="Amostragem por hash.")
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            write_review(out, binding, [act, second, third])
            html = (out / "caderno.html").read_text()
            form = (out / "respostas-pendentes.md").read_text()
        for expected in ["Texto &lt;literal&gt;", "Exemplo &amp; registro", "Sem revogação expressa",
                         "1940-01-03", "1940-01-04", "abc", "2026-12-01", "1234",
                         "candidatos/12.jsonl", "Linha candidata ausente.", "vinculo-q2.md",
                         "Conferir vigência.", "Baixar página capturada", "fontes/anexo.bin",
                         "Página oficial do texto", "Anexo 1 na ALESP"]:
            self.assertIn(expected, html)
        self.assertNotIn('href="javascript:', html)
        self.assertNotIn("<form", html)
        self.assertIn("def", form)
        self.assertIn("ghi", form)
        for uid in ["12", "13", "14"]:
            self.assertIn(f"| {uid} | pendente | pendente | pendente |", form)
        self.assertIn("OAB", form)

    def test_metadata_never_appears_as_article_and_full_text_fallback_uses_heading(self):
        from overlay.release.q2_render import article_excerpt
        metadata = {"availability": "metadata_only", "text": "Artigo 1º - Uma ementa."}
        self.assertIsNone(article_excerpt(metadata))
        self.assertIsNone(article_excerpt({"availability": "full_text", "text": "Somente preâmbulo"}))
        body = "Preâmbulo\nArtigo 1º - Primeiro.\nParágrafo único. Tem efeito.\nArtigo 2º - Segundo."
        self.assertEqual(article_excerpt({"availability": "full_text", "text": body}),
                         "Artigo 1º - Primeiro.\nParágrafo único. Tem efeito.")
        historical = "O Presidente etc.\nArt. Unico. - Fica erecta em freguezia a capella."
        self.assertEqual(article_excerpt({"availability": "full_text", "text": historical}),
                         "Art. Unico. - Fica erecta em freguezia a capella.")
