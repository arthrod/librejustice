# Rio Grande do Sul legislative inventory

The statewide act count remains unknown. On 6 December 2026 the state's service directory identified the Assembleia Legislativa as the operator of the legislation search. The previous Assembly probe had no HTTP response. During this investigation, the Assembly's robots request timed out after 14 seconds without response headers. We stopped before accessing Assembly content or terms. Casa Civil manages a separate collection. Its 6 December export and reuse inquiry is still recorded as sent. We made no further contact with Casa Civil or Projeto LexML. [Assembly service directory](https://www.rs.gov.br/carta-de-servicos/servicos?servico=381) · [Outreach registry](../../manifests/access-requests.json)

## Open-data catalogue

Dados RS publishes its catalogue as paginated HTML. We froze the complete result listing and compared distinct dataset links with the portal's declared total. We reviewed the published dataset titles and brief listing descriptions for state laws, decrees, normative acts, legislative registers and Gazette indexes. None identifies a statewide act inventory. The catalogue includes statewide economic and administrative statistics. A dataset grouped by nature of legal entity (“natureza jurídica”), for example, counts entities. Dataset resources outside this listing were not examined. [Official catalogue](https://dados.rs.gov.br/dataset/) · [Open-data policy](https://dados.rs.gov.br/about)

The catalogue's robots file disallows the API, revisions, ratings and dataset history. Every catalogue page was fetched through its published pagination link. No request targeted a disallowed path. The first policy-page response followed the robots response by eight seconds according to the server's Date headers, two seconds short of the published ten-second crawl delay. All pagination requests waited eleven seconds after the preceding response. The portal describes free reuse of public open data. We did not infer permission to redistribute individual linked datasets. [Robots rules](https://dados.rs.gov.br/robots.txt)

## Historical archive

The Arquivo Histórico do Rio Grande do Sul publishes a complete PDF finding aid for the Fundo Documental Legislação. Section 3.1.2, *Legislação Estadual*, lists 266 distinct shelf identifiers. The first row explicitly identifies incomplete state laws for 1971–1974. Some collections cover overlapping dates, and some titles give ranges of act numbers. Counting those numbers would introduce unverified statutes. Replay hashes each printed year field together with its shelf identifier. Shelf 650 has a two-line year field. The host's robots file allows the PDF and the terms describe browser compatibility. A bulk redistribution licence was not established. [Finding aid](https://cultura.rs.gov.br/upload/arquivos/carga20211050/27135049-legislacao-merged.pdf) · [Terms](https://cultura.rs.gov.br/termos-de-uso) · [Robots rules](https://cultura.rs.gov.br/robots.txt)

## Gazette edition 72

The existing official PDF for 17 April 2018 contains two complete sections of numbered acts under *Atos do Governador*. *Leis* begins on page 5, *Decretos* on page 8 and *Atos de Delegação de Competência* on page 21. The first two sections contain four laws and eight decrees. All twelve have distinct printed type and number and a signature date of 16 April 2018. The list in [summary.json](summary.json) gives each act's ID and heading page. This denominator applies to these two sections of this edition only. It does not measure the other sections, historical coverage, or current legal status. [Official issue](https://www.pge.rs.gov.br/upload/arquivos/201804/17083441-doe-ultimo-17042018.pdf)

The Gazette and state service directory were replayed from prior captures. Both earlier robots files allow the public paths. The PGE terms describe browser compatibility. The directory links its terms page, but the prior capture did not document a reuse grant. No bulk permission follows from either prior capture. [PGE terms](https://pge.rs.gov.br/termos-de-uso) · [Directory terms](https://www.rs.gov.br/termos-de-uso)

## Offline replay

From the repository root, run the following with Python 3 and Poppler's `pdftotext` installed.

```sh
python3 overlay/inventories/rs_estadual/replay.py
```

[sources.json](sources.json) records the source URL, time, size, media type and SHA-256 for each capture. New response times use the server's HTTP Date. The prior captures use the original retrieval times. The earlier robots checks have no separately recorded timestamp. ZIP entries preserve the response bodies. The replay verifies the bytes, reconciles the catalogue page totals, validates the archive shelf identifiers and extracts the Gazette headings between the printed section boundaries. It fails on disagreement with the reviewed [summary](summary.json).
