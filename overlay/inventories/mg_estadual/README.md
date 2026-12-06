# Minas Gerais inventory evidence

The Secretaria de Estado de Fazenda (SEF) lists 232 distinct law identities in its chronological tax-legislation directory. The 238 table entries cover 44 represented years from 1968 through 2026. Six 2020 entries occur twice. The 2024 identities match all nine on the separately frozen SEF annual list. The directory includes Lei 8.137/1990, expressly labelled federal. Its subject and jurisdiction mix preclude a statewide denominator. [Publisher directory](https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/leis/indice_cronologico.html)

From the repository root, compare the replay with the frozen identity list.

```sh
python3 overlay/inventories/mg_estadual/replay.py | diff - overlay/inventories/mg_estadual/acts.csv
```

The replay checks the decompressed capture hash, reads every table cell, validates every printed enactment date, and compares the law number and year with the first link when present. One printed law, 24.470/2023, has no link. The CSV retains that row and each identity's occurrence count. The federal flag records an explicit label. The remaining identities have no such label. A separate capture of Lei 9.520/1987 contains articles 23 and 32 separated by printed omission markers. The SEF page includes the signature but supplies only an excerpt. It is registered as an act record and excluded from full-text coverage. The compressed capture's URL, time and stored-byte digest are registered in [captures.yaml](../../fixtures/captures.yaml).

## Archived fiscal publications

Of 232 directory identities, 216 have a frozen same-origin response in `chronological/`. Each receipt records the requested URL, retrieval time and SHA-256 of the decompressed response. Nine other acts belong to the existing 2024 annual import. Five entries link to the Assembly, one is labelled federal and one lacks a link.

Run the directory replay above, then verify the receipts and page titles from the repository root.

```sh
PYTHONPATH=. uv run --with pyyaml --with jsonschema python overlay/inventories/mg_estadual/verify_archive.py
```

Two responses require checking the body to identify the act. The browser title of Lei 13.438/1999 omits its number. The page for Lei 14.559/2002 displays 14.366 in the browser title and outer heading, while the statutory text opens with 14.559 and the date 30 December 2002. The archive count measures retrieved pages. Completeness, editions and annexes require separate text review.

The normal candidate contains all 231 state-law identities from this fiscal directory. It imports the nine annual laws and thirty-three reviewed chronological laws with their full text. The other 189 records retain the indexed identity and publisher link. Where the directory supplies no act link, the record links to the directory itself. Their text and legal status remain unverified. The previous five additions are 23.705/2020, 23.869/2021, 24.612/2023, 25.359/2025 and 25.525/2025. Their archived copies contain 53 operative articles. References to other laws and their annexes remain inside the amending articles. Lei 25.525 states a ninety-day interval before commencement. The candidate retains that clause and the specific date recorded by the Assembly.

An earlier reviewed batch adds Laws 23.801/2021, 23.894/2021, 24.632/2023, 25.367/2025 and 25.378/2025. Their copies contain 88 numbered articles, including an article that the publisher marks vetoed. Independent comparison retained all 507 annex table rows from Laws 24.632 and 25.367, including publisher placeholders. The text of Law 25.378 preserves its separate periods for fiscal effects.

The latest batch adds Laws 25.144/2025, 25.540/2025, 25.626/2025 and 25.933/2026. The replay recognizes both printed signatories and preserves the explicit veto of the annex of Law 25.144. Law 24.431/2023 remains a metadata-only record because the captured HTML flattens two formulas into separate lines without their division notation. [Ficha da ALMG](https://www.almg.gov.br/legislacao-mineira/LEI/24431/2023)

The verified legacy layout of Law 10.102/1990 places the gazette date under the heading and uses a two-line governor signature. The replay retains the extra hyphen printed in Article 2 and preserves the quoted amendment within Article 1. For Law 9.944/1989, the Assembly’s original distinguishes the operative Article 9 from the quoted Article 9 inside Article 8. The SEF replay uses that distinction for the frozen edition and retains the punctuation printed in the source. [Texto original da ALMG](https://www.almg.gov.br/legislacao-mineira/texto/LEI/9944/1989/)

Laws 24.112/2022 and 25.974/2026 retain all rows of their fee tables, including the two header columns that span two rows. The table replay keeps the values in their original columns. Law 24.313/2023 remains metadata-only because the publisher supplies excerpts.

The [commencement observations](almg-commencement.json) record the Assembly’s published dates for Laws 23.858/2021 and 25.525/2025. Each entry is bound to the SEF capture digest, gazette publication date and operative article. The Assembly pages were consulted individually. The registry records the visible notice and its URL. Direct archive retrieval was unavailable. [Lei 23.858](https://www.almg.gov.br/legislacao-mineira/LEI/23858/2021) · [Lei 25.525](https://www.almg.gov.br/legislacao-mineira/LEI/25525/2025)

Laws 23.628/2020 and 23.637/2020 each retain three operative articles. The SEF editions also retain their numbered references to implementing decrees after the signature. The import keeps those references outside the article text.

## Statewide candidates

The ALMG documents a statewide CSV beginning in 1947. Previous probes timed out. A third-party coverage note reported a robots exclusion; the current robots check also timed out. The Assembly dataset remains unverified. The executive open-data catalogue returned an administrative HTTP 403 on its robots request. Activity on both sources ended at preflight. [Assembly documentation recorded in the survey](https://dadosabertos.almg.gov.br/documentacao/arquivos/legislacao-mineira) · [Prior robots observation](https://precedentes.com.br/cobertura)

The executive Consultoria Técnico-Legislativa publishes a selection policy for its gazette-derived collection. It covers laws and many decrees, excludes decrees solely for supplementary credit, and selects additional classes by subject. Its public directory offered an interactive form. No bulk file or list of all identifiers appeared among the published links. Its legal notice resolved to a generic application shell. [Selection policy](https://www.pesquisalegislativa.mg.gov.br/PoliticaSelecao.aspx) · [Public search](https://www.pesquisalegislativa.mg.gov.br/Legislacao.aspx)

SEF's robots file returned 404. Its legal notice restricts reproduction of government marks and identifies responsibility for maintaining the published information. No express bulk reuse licence was identified. Each host's observed status, UTC time, body length and body digest are in the [access receipts](access.json). [SEF legal notice](https://www.fazenda.mg.gov.br/export/utilidades/aspectos_legais.html)
