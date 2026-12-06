# State legislation sources

E1 has a legislature entry for all 26 states and the Federal District. A sampled row identifies an individual law capture. Inventory scope and count provenance are recorded separately. The [machine-readable registry](../../overlay/manifests/state-sources.json) records the legislature, inventory, law text, compilation, revocation evidence, access terms and count provenance. A null field means evidence is outstanding.

| UF | Legislature | Status | Evidence |
| --- | --- | --- | --- |
| AC | Assembleia Legislativa do Acre | unverified | Directory entry only |
| AL | Assembleia Legislativa de Alagoas | unverified | Directory entry only |
| AM | Assembleia Legislativa do Amazonas | sampled | [Inventory](https://sapl.al.am.leg.br/norma/pesquisar?salvar=Pesquisar). Original law PDF and SAPL relationship field. |
| AP | Assembleia Legislativa do Amapá | sampled | [Inventory](https://elegis.al.ap.leg.br/portal/legislacao). Consolidated HTML, articles through 278, DOE 0585 of 1993-05-13. |
| BA | Assembleia Legislativa da Bahia | unverified | Portal returned HTML |
| CE | Assembleia Legislativa do Ceará | unverified | Portal returned HTML |
| DF | Câmara Legislativa do Distrito Federal | unverified | Portal returned HTML |
| ES | Assembleia Legislativa do Espírito Santo | blocked | No response within 20 s |
| GO | Assembleia Legislativa de Goiás | unverified | Portal returned HTML |
| MA | Assembleia Legislativa do Maranhão | unverified | Directory entry only |
| MG | Assembleia Legislativa de Minas Gerais | blocked | No response within 20 s |
| MS | Assembleia Legislativa de Mato Grosso do Sul | unverified | Directory entry only |
| MT | Assembleia Legislativa de Mato Grosso | unverified | Directory entry only |
| PA | Assembleia Legislativa do Pará | sampled | [Inventory](https://bancodeleis.alepa.pa.gov.br/). Assembly PDF, arts. 1–8, DOE 36.851 extra edition of 2026-11-24. |
| PB | Assembleia Legislativa da Paraíba | unverified | Directory entry only |
| PE | Assembleia Legislativa de Pernambuco | unverified | Portal returned HTML |
| PI | Assembleia Legislativa do Piauí | unverified | Directory entry only |
| PR | Assembleia Legislativa do Paraná | unverified | Portal returned HTML |
| RJ | Assembleia Legislativa do Rio de Janeiro | unverified | Portal returned HTML |
| RN | Assembleia Legislativa do Rio Grande do Norte | unverified | Directory entry only |
| RO | Assembleia Legislativa de Rondônia | unverified | Directory entry only |
| RR | Assembleia Legislativa de Roraima | blocked | [Inventory](https://al.rr.leg.br/categoria/leis-ordinarias/). SAPL robots.txt returned 403. No law bytes acquired. |
| RS | Assembleia Legislativa do Rio Grande do Sul | blocked | No response within 20 s |
| SC | Assembleia Legislativa de Santa Catarina | unverified | Portal returned HTML |
| SE | Assembleia Legislativa de Sergipe | unverified | Directory entry only |
| SP | Assembleia Legislativa de São Paulo | sampled | Pinned LC 863/1999 |
| TO | Assembleia Legislativa do Tocantins | blocked | [Inventory](https://www.al.to.leg.br/legislacaoEstadual). Assembly connections failed and state document hosts timed out. No law bytes acquired. |

## Source evidence

Legislature names and hostnames come from the [UNALE directory](https://unale.org.br/portal-ales-2/). The publisher field identifies the legislature. A government legislation portal in the probe field may have a different operator.

The plan author's 2026-12-05 portal check produced twelve URL observations across eleven units. The registry transcribes the request URL, response code and downloaded byte count from the recorded output at 12:19 UTC. Eight units returned HTML. Three timed out from that machine (curl code 000, represented by a null HTTP status). “Blocked” applies to those attempts only. “Unverified” covers both a directory entry alone and a responsive portal without a law capture. The author's scratchpad also contained a LexML security-check page. It supplies no state law text, inventory count or permission for bulk access.

São Paulo's 181,360 records are acts of multiple types in the [frozen ALESP inventory](../../overlay/inventories/sp_estadual/summary.json). The total measures XML records, regardless of text availability. The original LC 863/1999 and its consolidated HTML are separate publisher captures. Their URLs, retrieval times and SHA-256 digests are in the [capture manifest](../../overlay/fixtures/captures.yaml). The inventory supplies status codes; coverage of revocation history across the collection remains unresolved. São Paulo’s access terms remain unverified.

### Northern survey evidence

- **AM.** SAPL’s unfiltered search reported 15,044 norms across act types. It links Law 8.637/2026 as original text and reports no later alterations on that record. The PDF contains articles 1–8. The footer’s share-alike wording conflicts with its CC BY 4.0 link. The robots policy specifies a 60-second delay. [SAPL search](https://sapl.al.am.leg.br/norma/pesquisar?salvar=Pesquisar)
- **AP.** eLegis offers paginated searches by year and type, gazette references and full-text links. Its consolidated Law 0066/1993 identifies DOE 0585 of 13 May 1993, subsequent promulgations and provision-level repeals. The survey established neither a collection count nor reuse terms. [Consolidated law](https://elegis.al.ap.leg.br/portal/legislacao/290)
- **PA.** ALEPA’s search reported 30,515 records including multiple act types. Its documented API returns active database records, at most 50 per call, and asks clients to filter queries, space requests and minimize local storage. The Assembly PDF names the governor and the extra edition of DOE 36.851 and identifies the gazette as authoritative. Redistribution terms and current legal force remain unresolved. A separate state SISLEIS host timed out during the robots check. [API documentation](https://bancodeleis.alepa.pa.gov.br/api.php)
- **RR.** The Assembly describes SAPL as its state legislation collection. A publicly indexed PDF identifies Law 2.050/2024. The SAPL host denied the robots request, so the survey ended before the PDF request. Current force, inventory size and reuse terms remain unresolved. [Assembly description](https://al.rr.leg.br/2026/01/15/marco-historico-plataforma-legislativa-supera-200-mil-acessos-e-aproxima-o-cidadao-do-parlamento/) · [Indexed PDF](https://sapl.al.rr.leg.br/media/sapl/public/normajuridica/2024/4703/lei_2.050.pdf)
- **TO.** The indexed Assembly search shows ordinary laws, gazette citations and PDF links. Neither Assembly hostname accepted the HTTPS connection. Robots checks for the state document and gazette hosts timed out. The indexed state copy of Law 1.917 of 17 April 2008 cites DOE 2.633. Its bytes, current force, inventory count and reuse terms remain unverified. [Assembly search](https://www.al.to.leg.br/legislacaoEstadual) · [Indexed state PDF](https://central.to.gov.br/download/246019)

The AM and PA fixtures preserve the result pages supporting the displayed counts. Neither count measures verified full-text coverage.

## Bulk access requests

The [request registry](../../overlay/manifests/access-requests.json) records written requests sent to the Senate's Projeto LexML, the Espírito Santo Assembly and the Rio Grande do Sul Casa Civil. Each office was asked for an inventory export or API, incremental updates and reuse conditions. A sent request leaves access terms unresolved until a publisher replies. The RS request concerns the Casa Civil collection identified by the state's service directory. The Assembly and Casa Civil are separate publishers.

Minas Gerais publishes [download documentation for its legislation dataset](https://dadosabertos.almg.gov.br/documentacao/arquivos/legislacao-mineira). The earlier timeout affected the portal URL recorded in the probe. Inventory counts, historical coverage and a pinned law still need verification against the Assembly's dataset.
