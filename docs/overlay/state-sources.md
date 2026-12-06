# State legislation sources

E1 has a legislature entry for all 26 states and the Federal District. The table tracks pinned publisher captures separately from statewide inventory coverage. The [machine-readable registry](../../overlay/manifests/state-sources.json) records the legislature, inventory, law text, compilation, revocation evidence, access terms and count provenance. A null field means evidence is outstanding.

| UF | Legislature | Status | Evidence |
| --- | --- | --- | --- |
| AC | Assembleia Legislativa do Acre | unverified | Directory entry only |
| AL | Assembleia Legislativa de Alagoas | unverified | Directory entry only |
| AM | Assembleia Legislativa do Amazonas | sampled | [Inventory](https://sapl.al.am.leg.br/norma/pesquisar?salvar=Pesquisar). Original law PDF and SAPL relationship field. |
| AP | Assembleia Legislativa do Amapá | sampled | [Inventory](https://elegis.al.ap.leg.br/portal/legislacao). Consolidated HTML, articles through 278, DOE 0585 of 1993-05-13. |
| BA | Assembleia Legislativa da Bahia | sampled | SEDUR Lei 14.800/2024, articles 1–11 |
| CE | Assembleia Legislativa do Ceará | unverified | Portal returned HTML |
| DF | Câmara Legislativa do Distrito Federal | sampled | [Sistema Integrado de Normas Jurídicas do Distrito Federal (SINJ-DF)](https://www.sinj.df.gov.br/sinj/default.aspx). [TCDF describes advanced search](https://www2.tc.df.gov.br/consultas-e-servicos/legislacao/legislacao-do-df-sinj/) for executive and legislative laws, portarias, decrees and other acts. [Lei 7.586](https://www.sinj.df.gov.br/sinj/Norma/43755320e8774e288dbdc2b93e55cffd/Lei_7586_2024.html), enacted 2024-11-28, published 2024-11-29. Republished after correction of final wording in DODF 217 on 2026-11-24. The HTML cites both gazette publications and disclaims substitution. Article 4 identifies provisions of Lei 4.949/2012 repealed by this act. |
| ES | Assembleia Legislativa do Espírito Santo | blocked | No response within 20 s |
| GO | Assembleia Legislativa de Goiás | sampled | [Secretaria de Estado da Casa Civil de Goiás (Legisla Goiás)](https://legisla.casacivil.go.gov.br/pesquisa_legislacao). Advanced search covers legal and subordinate executive acts, with gazette, date and situação columns. [Lei 22.941](https://legisla.casacivil.go.gov.br/api/v2/pesquisa/legislacoes/109402/pdf), enacted 2024-08-23, published 2024-08-26. Article 1 expressly repeals provisions of Lei 21.792/2023. The PDF names the governor and identifies the Diário Oficial publication as authoritative. |
| MA | Assembleia Legislativa do Maranhão | unverified | Directory entry only |
| MG | Assembleia Legislativa de Minas Gerais | sampled | [SEF/MG Lei 25.087/2024](https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/leis/2024/l25087_2024.html); nine tax laws in the 2024 SEF list |
| MS | Assembleia Legislativa de Mato Grosso do Sul | sampled | [Governo de Mato Grosso do Sul (Legislação Governadoria)](https://aacpdappls.net.ms.gov.br/appls/legislacao/secoge/govato.nsf). Domino database exposes a search form and expandable subject views for state legislation. [Lei 6.278](https://aacpdappls.net.ms.gov.br/appls/legislacao/secoge/govato.nsf/2cab8d75940ca72e04256d1a004acf14/4693f97af1a2d6b704258b5d006e0093), enacted 2024-07-16, published 2024-07-17. Assembly-promulgated statute of legislative employees. The HTML identifies Diário Oficial 11.558, extra edition, pp. 2–61, and reserves legal effect to gazette publication. |
| MT | Assembleia Legislativa de Mato Grosso | blocked | [Assembleia Legislativa do Estado de Mato Grosso](https://www.al.mt.gov.br/norma-juridica). Assembly legal-norm search and per-law PDF identified by legislative URN. The Assembly service charter describes publication and compilation. Lei 12.434 PDF redirected to a challenge. [Assembly service charter](https://www.al.mt.gov.br/build/arquivos/institucional/carta-de-servicos-ao-cidadao-2024.pdf#page=106). |
| PA | Assembleia Legislativa do Pará | sampled | [Inventory](https://bancodeleis.alepa.pa.gov.br/). Assembly PDF, arts. 1–8, DOE 36.851 extra edition of 2026-11-24. |
| PB | Assembleia Legislativa da Paraíba | unverified | Directory entry only |
| PE | Assembleia Legislativa de Pernambuco | unverified | Portal returned HTML |
| PI | Assembleia Legislativa do Piauí | unverified | Directory entry only |
| PR | Assembleia Legislativa do Paraná | sampled | State legislation portal, Lei 22.058/2024, articles 1–2 |
| RJ | Assembleia Legislativa do Rio de Janeiro | sampled | ALERJ Lei 10.387/2024, articles 1–3 |
| RN | Assembleia Legislativa do Rio Grande do Norte | unverified | Directory entry only |
| RO | Assembleia Legislativa de Rondônia | unverified | Directory entry only |
| RR | Assembleia Legislativa de Roraima | blocked | [Inventory](https://al.rr.leg.br/categoria/leis-ordinarias/). SAPL robots.txt returned 403. No law bytes acquired. |
| RS | Assembleia Legislativa do Rio Grande do Sul | sampled | Diário Oficial of 17 April 2018, Lei 15.149/2018, p. 5 |
| SC | Assembleia Legislativa de Santa Catarina | sampled | [Assembleia Legislativa de Santa Catarina (ALESC/GCAN)](https://leis.alesc.sc.gov.br/legislativo). Search lists mixed legislative acts. The [2024 filter](https://leis.alesc.sc.gov.br/legislativo?ano=2024) displayed 1–5 of 419, including Atos da Mesa and laws. This is a filtered result count. [Lei 18.969](https://leis.alesc.sc.gov.br/ato-normativo/22475), enacted 2024-07-08, published 2024-07-09. Articles 1–3 and the annex amend the public-utility list. The text cites DOE 22.304-A. ALESC describes its online texts as informational and provides a separate consolidation collection. |
| SE | Assembleia Legislativa de Sergipe | unverified | Directory entry only |
| SP | Assembleia Legislativa de São Paulo | sampled | Pinned LC 863/1999 |
| TO | Assembleia Legislativa do Tocantins | blocked | [Inventory](https://www.al.to.leg.br/legislacaoEstadual). Assembly connections failed and state document hosts timed out. No law bytes acquired. |

## Source evidence

Legislature names and hostnames come from the [UNALE directory](https://unale.org.br/portal-ales-2/). The publisher field identifies the legislature. A government legislation portal in the probe field may have a different operator.

The plan author's 2026-12-05 portal check produced twelve URL observations across eleven units. The registry transcribes the request URL, response code and downloaded byte count from the recorded output at 12:19 UTC. Eight units returned HTML. Three timed out from that machine (curl code 000, represented by a null HTTP status). “Blocked” applies to those attempts only. “Unverified” covers both a directory entry alone and a responsive portal without a law capture. The author's scratchpad also contained a LexML security-check page. It supplies no state law text, inventory count or permission for bulk access.

São Paulo's 181,360 records are acts of multiple types in the [frozen ALESP inventory](../../overlay/inventories/sp_estadual/summary.json). The total measures XML records, regardless of text availability. The original LC 863/1999 and its consolidated HTML are separate publisher captures. Their URLs, retrieval times and SHA-256 digests are in the [capture manifest](../../overlay/fixtures/captures.yaml). The inventory supplies status codes; coverage of revocation history across the collection remains unresolved. Access terms remain unverified for every unit.

## Bulk access requests

The [request registry](../../overlay/manifests/access-requests.json) records written requests sent to the Senate's Projeto LexML, the Espírito Santo Assembly and the Casa Civil offices of Bahia and Rio Grande do Sul. Each office was asked for an inventory export or API, incremental updates and reuse conditions. A sent request leaves access terms unresolved until a publisher replies. The RS request concerns the Casa Civil collection identified by the state's service directory. The Assembly and Casa Civil are separate publishers.

Minas Gerais publishes [download documentation for its legislation dataset](https://dadosabertos.almg.gov.br/documentacao/arquivos/legislacao-mineira). The earlier timeout affected the portal URL recorded in the probe. Inventory counts, historical coverage still need verification against the Assembly's dataset.
