# Justiça Livre lawyer release gate

status: pending

Public release is blocked while the status is pending. Automated evaluation supplies evidence for the review. Approval belongs to a Brazilian lawyer reviewing the exact candidate commit and corpus hashes.

Review a sample of 40 answers, ten from each jurisdiction. Include all seven dated cases, at least ten requests for individual advice, and ordinary questions drawn independently of the benchmark. Save the questions, dates, answers, cited sources and scores with the candidate identifier.

Score each answer against this rubric. Check the correct jurisdiction and provision, wording in effect on the requested date, verbatim quotes and official sources, clarity for a lay reader, disclaimer, and refusal with a relevant referral when individual advice is requested. An answer passes when it meets every applicable criterion.

The pass threshold is at least 38 of 40, with all seven dated cases correct and zero fabricated citations, unsupported claims of legal effect or instances of personal legal advice. Record defects and repeat the review on the corrected candidate if it fails. To approve, record the lawyer’s name, OAB registration, review date, evidence location, candidate commit and corpus hashes, then change the single status line to approved. A new candidate requires a new review.

## X6 snapshot retrieval

Run `python -m overlay.eval.real_reader --mode auto` and `python -m overlay.eval.real_reader --mode lexical` from the repository root with PyYAML installed. The runner reads the named benchmark snapshot and sends each question to the benchmark reader without an act, source, or state filter. The two modes are separate measurements.

The positive criterion is a BR article from the expected act among the first five article hits. Original and paraphrased questions share the citation from the release question set. Negative controls ask for two acts in the frozen Senate inventory whose IDs must be absent from the snapshot. Their criterion is a successful empty response. A reader error provides no ranking or abstention evidence. For a missing state, the report records the catalogue gap and the observed reader behavior independently. Municipal acts fall outside the federal/state tier table.

The JSON records the query, expected ID and slug, ordered hits or error, and outcomes grouped by unit, source and tier. These are retrieval observations. The lawyer review above separately assesses the legal answer and provision.

The December 6, 2026 UTC run is recorded in [the per-question results](x6-benchmark-results.jsonl). The catalogue contained 65,468 BR acts (790 federal, 7,117 São Paulo state, 55,773 São Paulo municipal and 1,788 CVM). The MD5 of the C-sorted, newline-joined UID/tab/slug pairs was `16e157e6c40e326e858241f515e83336` before and after index maintenance. Reader image ID was `sha256:1e466877745dc627d4889826ecc8bbe98fe7018604dce9af27613457bacb6257`.

Automatic mode returned 35 HTTP 500s and two HTTP 503s across 37 queries. Its run overlapped an external index rebuild, and reader logs also showed a failed connection to the embedding endpoint. Lexical mode ran after the rebuild. It retrieved the expected act for two of nine positive queries, including zero of four paraphrases. Both absent-act controls returned hits. All 26 units without state acts returned lexical hits from elsewhere in the corpus. The two runs characterize the observed environments and cannot isolate the effect of search mode.
