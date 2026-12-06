from unittest import TestCase

from overlay.ingest.parsers.federal.audit_attachments import audit_attachments


class AttachmentAuditTest(TestCase):
    def audit(self, source, text=""):
        return audit_attachments(source.encode(), {"text": text, "articles": []},
                                 source_url="https://legis.senado.leg.br/norma/1/publicacao/2")

    def test_missing_inline_annex_tail(self):
        source = "<p>Art. 1º Conforme o anexo I.</p><p>ANEXO I</p><p>Limite 40.</p><p>Total 50.</p>"
        result = self.audit(source, "Art. 1º Conforme o anexo I. ANEXO I Limite 40.")
        self.assertEqual(result["status"], "defect")
        self.assertIn("Total 50.", str(result["defects"]))

    def test_keeps_each_image_link_and_absent_second_annex(self):
        source = ('<p>Conforme os anexos I e II.</p><p>ANEXO I</p><p>Limite 40.</p>'
                  '<a href="scan.pdf">Original</a><img src="figura.png">'
                  '<object data="form.tif"></object><p>&lt;&lt;Anexo II&gt;</p>')
        result = self.audit(source, "ANEXO I Limite 40.")
        self.assertEqual(result["status"], "unreviewable")
        for text in ["scan.pdf", "figura.png", "form.tif", "Anexo II"]:
            self.assertIn(text, str(result["references"]))

    def test_multiple_references_with_only_one_heading(self):
        result = self.audit("<p>Aplicam-se os Anexos I e II.</p><p>ANEXO I</p><p>Cota 5.</p>",
                            "Aplicam-se os Anexos I e II. ANEXO I Cota 5.")
        self.assertEqual(result["status"], "unreviewable")

    def test_intact_inline_annex(self):
        result = self.audit("<p>Vide Anexo I.</p><p>ANEXO I</p><p>Limite 40.</p>",
                            "Vide Anexo I. ANEXO I Limite 40.")
        self.assertEqual(result["status"], "reviewed")

    def test_decorative_wrapper_does_not_add_references(self):
        source = '<html><body><img src="logo.png"><html><body><p>Art. 1º.</p></body></html></body></html>'
        self.assertEqual(self.audit(source)["references"], [])

    def test_own_numbered_annex_absent_at_signature(self):
        src = ("<p>Art. 1º Aplicam-se os Anexos I e II deste decreto.</p>"
               "<p>Brasília, 2 de maio de 1988; 100º da República.</p><p>Ministro</p>")
        self.assertEqual(self.audit(src)["status"], "defect")

    def test_table_slot_followed_by_certification(self):
        src = ("<p>ANEXO II</p><p>TABELAS.</p>"
               "<p>A Secretaria-Geral da Associação será depositária deste Protocolo.</p>")
        result = self.audit(src, "A Secretaria-Geral da Associação será depositária deste Protocolo.")
        self.assertEqual(result["status"], "defect")

    def test_external_annex_is_recorded(self):
        src = "<p>Aplicam-se os valores do Anexo II da Lei nº 7.624, de 1987.</p>"
        result = self.audit(src)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(result["references"][0]["kind"], "external_reference")

    def test_repeated_inline_cell_requires_second_occurrence(self):
        src = "<p>ANEXO I</p><table><tr><td>Linha</td><td>100</td><td>100</td></tr></table>"
        self.assertEqual(self.audit(src, "ANEXO I Linha 100")["status"], "defect")

    def test_one_numbered_annex_does_not_discharge_other_terms(self):
        for other in ["o anexo técnico", "os anexos complementares", "a tabela"]:
            with self.subTest(other=other):
                sentence = f"O Anexo I e {other} integram esta Lei."
                source = f"<p>{sentence}</p><p>ANEXO I</p><p>Limite 40.</p>"
                result = self.audit(source, f"{sentence} ANEXO I Limite 40.")
                self.assertEqual(result["status"], "unreviewable")

    def test_accompanying_instrument_requires_printed_material(self):
        opening = ("<p>Art. 1º Seus estatutos, que acompanham este Decreto, terão validade.</p>"
                   "<p>Brasília, 2 de maio de 1988; 100º da República.</p><p>Ministro</p>")
        self.assertEqual(self.audit(opening)["status"], "defect")
        complete = opening + "<p>ESTATUTOS DA ASSOCIAÇÃO</p><p>Art. 1º A associação terá sede no Brasil.</p>"
        result = self.audit(complete, "ESTATUTOS DA ASSOCIAÇÃO Art. 1º A associação terá sede no Brasil.")
        self.assertEqual(result["status"], "reviewed")

    def test_alternative_reference_words_are_recorded(self):
        for label in ["desenho", "planilha", "leiaute", "documento em apenso", "parte integrante"]:
            with self.subTest(label=label):
                result = self.audit(f"<p>O {label} contém a especificação.</p>")
                self.assertEqual(result["status"], "unreviewable")

    def test_protocol_named_in_decree_and_retained_after_signatures(self):
        body = "<p>Art. 1º O Protocolo apenso por cópia ao presente decreto vigorará.</p>"
        signed = body + "<p>Brasília, 2 de maio de 1988; 100º da República.</p><p>Ministro</p>"
        self.assertEqual(self.audit(signed)["status"], "defect")
        src = signed + "<p>Quarto Protocolo Adicional</p><p>Normas de importação.</p>"
        self.assertEqual(self.audit(src, "Quarto Protocolo Adicional Normas de importação.")["status"], "reviewed")
        self.assertNotEqual(self.audit(src, "Quarto Protocolo Adicional")["status"], "reviewed")

    def test_regulation_issued_with_decree(self):
        decree = ("<p>Art. 1º Fica aprovado o Regulamento que com este baixa.</p>"
                  "<p>Brasília, 2 de maio de 1988; 100º da República.</p><p>Ministro</p>")
        self.assertEqual(self.audit(decree)["status"], "defect")
        complete = decree + "<p>REGULAMENTO</p><p>Art. 1º Regras gerais.</p>"
        self.assertEqual(self.audit(complete, "REGULAMENTO Art. 1º Regras gerais.")["status"], "reviewed")

    def test_staff_membership_does_not_hide_an_attachment_on_the_same_line(self):
        source = "<p>Pessoas estranhas aos quadros da Superintendência.</p>"
        result = self.audit(source)
        self.assertEqual(result["references"][0]["kind"], "staff_membership")
        mixed = self.audit(source.replace("Superintendência.", "Superintendência, conforme tabela."))
        self.assertTrue(mixed["gaps"])

    def test_numbered_survey_plan_requires_attributed_approval(self):
        source = "<p>Área constante da planta de situação n° 4.008, aprovada mediante ato do Diretor da Divisão de Concessão.</p>"
        self.assertEqual(self.audit(source)["references"][0]["kind"], "external_reference")
        self.assertTrue(self.audit(source.replace(", aprovada", ". Outra planta aprovada"))["gaps"])
        self.assertTrue(self.audit(source.replace(", aprovada", ", anexa a este decreto, aprovada"))["gaps"])

    def test_budget_and_abbreviated_docket_references_identify_the_external_source(self):
        for phrase in ("consignados em anexo ao Orçamento Geral da União",
                       "planta DE-3200.00-8100-942-PNE 010, constante Proc. MME n° 27000.003361/88-05"):
            self.assertEqual(self.audit(f"<p>{phrase}.</p>")["references"][0]["kind"], "external_reference")
            self.assertTrue(self.audit(f"<p>{phrase}, conforme tabela deste decreto.</p>")["gaps"])
        for phrase in ("consignados em anexo ao presente decreto",
                       "planta DE-3200.00-8100-942-PNE 010, constante Proc. MME a identificar"):
            self.assertTrue(self.audit(f"<p>{phrase}.</p>")["gaps"])

    def test_perimeter_sources_require_attribution_and_preserve_other_references(self):
        for phrase in (
            "A descrição técnica baseia-se na planta nº ASG-02/20.248, de 13-4-87, elaborada pela TELERJ.",
            "Perímetro (fonte de referência: Planta do imóvel elaborada pelo RT José da Silva).",
            "Perímetro (fontes de referência: Planta fornecida pelo proprietário e Foto n° 1.388).",
            "Perímetro (fonte de referência: planta fornecida pelo Projeto Fundiário Médio São Francisco, "
            "resultante dos trabalhos de medição e demarcação.)",
        ):
            self.assertEqual(self.audit(f"<p>{phrase}</p>")["references"][0]["kind"], "external_reference")
            self.assertTrue(self.audit(f"<p>{phrase} Ver tabela anexa.</p>")["gaps"])
        self.assertTrue(self.audit("<p>Planta do imóvel elaborada pelo RT José da Silva.</p>")["gaps"])

    def test_numbered_map_sheet_in_terminal_perimeter_sources(self):
        source = "Perímetro (fontes de referência: Carta DSG, folha SB.22-X-D-III, escala 1:100.000 e planta topográfica)."
        self.assertEqual(self.audit(f"<p>{source}</p>")["references"][0]["kind"], "external_reference")
        for incomplete in (source.replace("Carta DSG", "carta"),
                           source.replace("folha SB.22-X-D-III,", "folha sem identificação,"),
                           source.replace("topográfica", "topográfica integrante deste decreto"),
                           "Conforme tabela. " + source):
            self.assertTrue(self.audit(f"<p>{incomplete}</p>")["gaps"])

    def test_joined_administrative_dockets_require_both_numbers(self):
        phrase = "dos Processos MTb n° 24.000.007112/87 e, em apenso, n° 24.440.053500/87"
        self.assertEqual(self.audit(f"<p>{phrase}.</p>")["references"][0]["kind"], "external_reference")
        for unresolved in (phrase.replace("24.440.053500/87", "a identificar"),
                           phrase.replace("24.000.007112/87", "a identificar"),
                           phrase + " e tabela anexa", "A Ata de Retificação, em apenso, entrou em vigor."):
            self.assertTrue(self.audit(f"<p>{unresolved}</p>")["gaps"])

    def test_survey_plan_in_identified_agency_docket(self):
        reference = "planta constante do Processo PRONI N° 43000.101104/87-50"
        self.assertEqual(self.audit(f"<p>{reference}.</p>")["references"][0]["kind"], "external_reference")
        for text in (reference.replace("43000.101104/87-50", "a identificar"),
                     reference + " e tabela anexa a este decreto"):
            self.assertTrue(self.audit(f"<p>{text}.</p>")["gaps"])

    def test_clauses_accompany_a_numbered_ministerial_order(self):
        clause = "cláusulas que acompanham a mencionada Portaria MC n° 231/84"
        self.assertEqual(self.audit(f"<p>{clause}.</p>")["references"][0]["kind"], "external_reference")
        for unresolved in (clause.replace("231/84", "a identificar"), clause + " e tabela deste decreto"):
            self.assertTrue(self.audit(f"<p>{unresolved}.</p>")["gaps"])

    def test_military_staff_membership_requires_context_for_every_reference(self):
        for phrase in ("um Oficial‑General do Quadro de Médicos do Corpo de Saúde da Marinha",
                       "prevista para cada Corpo ou Quadro da respectiva Força"):
            self.assertEqual(self.audit(f"<p>{phrase}.</p>")["references"][0]["kind"], "staff_membership")
            self.assertTrue(self.audit(f"<p>{phrase}, conforme tabela anexa.</p>")["gaps"])
        self.assertTrue(self.audit("<p>Ver Quadro de Médicos do Corpo de Saúde da Marinha.</p>")["gaps"])
