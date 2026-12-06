# Bahia legislative inventory investigation

As of 6 December 2026 the tested publishers supplied **no verified statewide denominator**. The Assembly's complete two-page *Legislação interna* directory contains **39 entries**, of which **32 have distinct numbered act citations** (2003–2026). Seven rows are reports, annexes, tables, a commitment form or internal rules without numbered citations in the titles. The directory covers selected Assembly administration and transparency materials. It cannot measure the coverage of Bahia state laws. The existing SEDUR sample counts one captured law only.

## Evidence and access decisions

| Source | What the official evidence establishes |
| --- | --- |
| Casa Civil / LegisBahia | The prior survey stopped after its robots check. The [state registry](../../manifests/state-sources.json) records the stop and [access request registry](../../manifests/access-requests.json) records the pending request `casacivil-ba`. No new request was made to the publisher or portal. |
| [Bahia open-data catalogue](https://dados.ba.gov.br/) | Robots returned HTTP 404. The portal permits reproduction with attribution, integrity and third-party confidentiality. Its unfiltered CKAN package list returned all 22 public dataset slugs. They concern finance, procurement, public property, personnel, health and security. Parliamentary amendments here concern budget allocations. |
| [ALBA open data](https://www.al.ba.gov.br/transparencia/avisos2) | Robots returned HTTP 404. ALBA explicitly permits machine processing of open data and links its REST service directory on albalegis.nopapercloud.com.br. That host returned HTTP 403 to the robots request. The hosted directory, service terms and datasets were left unaccessed. |
| [ALBA atos normativos](https://www.al.ba.gov.br/transparencia/legislacao) | The statewide-laws icon leads to LegisBahia. A separate link leads to the Assembly's own internal legislation directory. Both pages of that directory were captured, including the enabled last-page link on page one and disabled last-page control on page two. The site's general footer reserves rights. No separate open licence was established for the linked documents. |
| SEI geoinformation archive | The earlier survey identified a PDF for Lei 13.828/2017 in a municipal-boundaries collection on ftp.sei.ba.gov.br. A request to its HTTPS robots.txt failed certificate validation (curl exit 60, expired certificate). Its reuse terms, directory and coverage remain unverified. |

## Offline replay

Run `python3 overlay/inventories/ba_estadual/replay.py --rows` from the repository root with Poppler's `pdftotext` available. This validates capture hashes, page boundaries, unique titles and numbered identities. It emits each publisher title and either its act type, number and year or a null identity. The rows come from the directory metadata. The replay checks two discrepancies against the linked primary PDFs:

- The directory labels Resolution 153 as 153/2025 in a row headed 2026. The gazette prints 153/2026.
- Resolution 110/2012 has a filename beginning “Ato”. Its document heading confirms the directory's resolution type.

[captures.json](captures.json) registers each response URL, HTTP date (UTC), status, byte length and SHA-256 of the original response body. Bodies used for replay are stored alongside it. Robots responses are represented by their receipts. Catalogue and directory capture bodies are complete. Only the two documents needed to resolve identity discrepancies were included.
