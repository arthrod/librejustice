//! Regional source research is frozen independently of the mounted serving snapshot.
use leptos::prelude::*;
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
struct Unit {
    uf: String,
    publisher: String,
    status: Status,
    enumeration: Option<String>,
    enumeration_documentation: Option<String>,
    probe: Option<Vec<Probe>>,
    portal_observation_pt: Option<String>,
    portal_observation_url: Option<String>,
    api_documentation: Option<String>,
    access_request_id: Option<String>,
    count: Option<u64>,
    sample: Option<Sample>,
    legislation_publisher: Option<String>,
    text_publisher: Option<String>,
    partial_inventory: Option<Subset>,
    filtered_result: Option<Subset>,
    verified_ingest: Option<VerifiedIngest>,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Status {
    Sampled,
    Blocked,
    Unverified,
}

#[derive(Deserialize)]
struct AccessRequest {
    id: String,
    publisher: String,
    contact_source: String,
    sent_date_utc: String,
    status: String,
}

#[derive(Deserialize)]
struct Probe {
    url: String,
    #[serde(alias = "at")]
    observed_at: Option<String>,
}

#[derive(Deserialize)]
struct Sample {
    title: String,
    display_title: Option<String>,
    url: String,
    record_url: String,
    publisher: Option<String>,
    fetched_at: Option<String>,
    law_date: Option<String>,
    #[serde(alias = "published_on")]
    publication_date: Option<String>,
    sha256: String,
}

#[derive(Deserialize)]
struct Subset {
    url: String,
    scope_pt: String,
    count: u64,
    fetched_at: Option<String>,
    method: Option<String>,
}

#[derive(Deserialize)]
struct VerifiedIngest {
    scope_pt: String,
    partial_inventory_count: u64,
    full_text: u64,
    metadata_only: u64,
    failed: u64,
}

#[derive(Deserialize)]
struct Sapl {
    status: String,
    uf: String,
    unique_ids: u64,
    total_entries: u64,
    publication: String,
}

#[derive(Deserialize)]
struct FrozenCoverage {
    inventory_sha256: String,
    tiers: BTreeMap<String, Tier>,
    store_sha256: String,
}

#[derive(Deserialize)]
struct Tier {
    inventory: u64,
    full_text: u64,
    metadata_only: u64,
    failed: u64,
}

fn source_link(url: String, label: impl Into<String>) -> impl IntoView {
    view! { <a class="underline" href=url>{label.into()}</a> }
}

fn captured(date: Option<String>) -> Option<impl IntoView> {
    date.map(|date| view! { <span>" · Captura: "<time datetime=date.clone()>{date.clone()}</time></span> })
}

fn subset_view(subset: Subset) -> impl IntoView {
    let method = subset
        .method
        .map(|method| format!(" (consulta por {method})"))
        .unwrap_or_default();
    view! {
        <p>"Recorte da consulta: "{subset.count}" registros · "
            {source_link(subset.url, format!("{}{method}", subset.scope_pt))}{captured(subset.fetched_at)}
        </p>
    }
}

fn verified_ingest_view(report: VerifiedIngest) -> impl IntoView {
    view! {
        <p>"Resultado da coleta: "{report.scope_pt}" "
            {report.partial_inventory_count}" inventariados · "{report.full_text}" com texto integral · "
            {report.metadata_only}" somente com metadados · "{report.failed}" com falha."
        </p>
    }
}

fn historical_sp() -> impl IntoView {
    let report: FrozenCoverage = serde_json::from_str(include_str!(
        "../inventories/sp_estadual/coverage-4141571c.json"
    ))
    .expect("frozen ALESP reconciliation");
    let rows = report
        .tiers
        .into_iter()
        .map(|(tier, row)| {
            view! {
                <tr><th scope="row">{tier}</th><td>{row.inventory}</td><td>{row.full_text}</td>
                    <td>{row.metadata_only + row.failed}</td></tr>
            }
        })
        .collect_view();
    view! {
        <details><summary>"Reconciliação histórica da ALESP"</summary>
            <p>"A: Constituição, emendas e leis. B: decretos numerados e decretos-leis. C: demais atos."</p>
            <p class="break-all">"Inventário (SHA-256): "{report.inventory_sha256}</p>
            <p class="break-all">"Arquivo histórico (SHA-256): "{report.store_sha256}</p>
            <table><caption>"Disponibilidade no arquivo histórico"</caption>
                <thead><tr><th>"Nível"</th><th>"Listados"</th><th>"Com texto"</th><th>"Sem texto"</th></tr></thead>
                <tbody>{rows}</tbody>
            </table>
        </details>
    }
}

pub(super) fn state_inventory(sp_coverage: impl Fn() -> AnyView) -> impl IntoView {
    let units: Vec<Unit> = serde_json::from_str(include_str!("../manifests/state-sources.json"))
        .expect("checked state source registry");
    let access_requests: Vec<AccessRequest> =
        serde_json::from_str(include_str!("../manifests/access-requests.json"))
            .expect("checked access requests");
    let sapl_reports = [
        include_str!("../inventories/sapl/ac/report.json"),
        include_str!("../inventories/sapl/al/report.json"),
        include_str!("../inventories/sapl/ro/report.json"),
    ]
    .map(|raw| serde_json::from_str::<Sapl>(raw).expect("checked SAPL inventory"));
    let unit_count = units.len();
    let sampled_count = units.iter().filter(|unit| unit.sample.is_some()).count();
    let sections = units.into_iter().map(|unit| {
        let status = match unit.status {
            Status::Sampled => "Amostra capturada",
            Status::Blocked => "Acesso restrito ao portal consultado",
            Status::Unverified => "Verificação pendente",
        };
        let probes = unit.probe.unwrap_or_default();
        let (official, label) = match (unit.enumeration, unit.enumeration_documentation) {
            (Some(url), _) => (Some(url), "Consulta oficial"),
            (None, Some(url)) => (Some(url), "Documentação oficial"),
            _ => (probes.first().map(|probe| probe.url.clone()), "Portal consultado"),
        };
        // The checked registry keeps the latest dated observation last, including survey receipts.
        let observation = probes.into_iter().rev().find_map(|probe| Some((probe.observed_at?, probe.url)))
            .map(|(date, url)| view! { <p>{source_link(url, "Última consulta registrada no levantamento")}" · "<time datetime=date.clone()>{date.clone()}</time></p> });
        let restriction = unit.portal_observation_url.zip(unit.portal_observation_pt)
            .map(|(url, label)| view! { <p>{source_link(url, label)}</p> });
        let documentation = unit.api_documentation
            .map(|url| view! { <p>{source_link(url, "Documentação da API")}</p> });
        let access = unit.access_request_id.and_then(|id| access_requests.iter().find(|r| r.id == id && r.status == "sent"))
            .map(|r| view! { <p>"Solicitação de acesso enviada a "{source_link(r.contact_source.clone(), r.publisher.clone())}" em "{r.sent_date_utc.clone()}" (UTC)."</p> });
        let sapl = sapl_reports.iter().find(|r| r.uf.eq_ignore_ascii_case(&unit.uf));
        let total = sapl.map(|report| report.total_entries).or(unit.count)
            .map(|count| format!("Total informado pela fonte: {count} registros."))
            .unwrap_or_else(|| "Total da fonte não informado.".into());
        let collected = sapl.map(|r| {
            let scope = if r.status == "complete" { "completa" } else { "parcial" };
            let publication = (r.publication == "pending").then_some(" Publicação do inventário SAPL pendente.");
            view! { <span>{format!(" Identificadores distintos na coleta {scope}: {}.", r.unique_ids)}{publication}</span> }
        });
        let sample = unit.sample.map(|sample| {
            let publisher = sample.publisher.or(unit.text_publisher).or(unit.legislation_publisher)
                .unwrap_or_else(|| unit.publisher.clone());
            let record = (sample.url != sample.record_url).then(|| source_link(sample.record_url, "Registro na fonte"));
            let capture = captured(sample.fetched_at)
                .map(IntoAny::into_any).unwrap_or_else(|| " · Data da captura não registrada".into_any());
            view! {
                <p>"Amostra: "{source_link(sample.url, sample.display_title.unwrap_or(sample.title))}" · "{publisher}{capture}</p>
                <p>{sample.law_date.map(|d| format!("Data do ato: {d}. "))}
                    {sample.publication_date.map(|d| format!("Publicação: {d}. "))}{record}</p>
                <details><summary>"Identificação da amostra (SHA-256)"</summary><p class="break-all">{sample.sha256}</p></details>
            }
        });
        let coverage = if unit.uf == "SP" {
            view! { {historical_sp()} {sp_coverage()} }.into_any()
        } else {
            view! { <p>"Níveis A, B e C — cobertura pendente."</p> }.into_any()
        };
        let anchor = format!("uf-{}", unit.uf);
        view! {
            <section class="mt-6" id=anchor>
                <h3 class="font-semibold">{unit.uf}" · "{unit.publisher}</h3>
                <p>"Pesquisa da fonte: "{status}" · "{official.map(|url| source_link(url,label))}</p>{documentation}{observation}{restriction}
                <p>{total}{collected}</p>
                {unit.partial_inventory.map(subset_view)}{unit.filtered_result.map(subset_view)}
                {unit.verified_ingest.map(verified_ingest_view)}
                {sample}
                {access}
                {coverage}
            </section>
        }
    }).collect_view();
    view! {
        <section aria-labelledby="cobertura-estadual" class="mx-auto w-full max-w-4xl px-4 py-12">
            <h2 id="cobertura-estadual" class="font-sans text-3xl">"Cobertura da legislação estadual"</h2>
            <p class="mt-3">{sampled_count}" de "{unit_count}" unidades da Federação têm amostra documental capturada. Os totais descrevem as fontes oficiais consultadas. A disponibilidade de texto no acervo depende da reconciliação com o arquivo servido."</p>
            {sections}
        </section>
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    fn unit<'a>(html: &'a str, uf: &str) -> &'a str {
        html.split_once(&format!("id=\"uf-{uf}\""))
            .unwrap()
            .1
            .split_once("</section>")
            .unwrap()
            .0
    }

    #[test]
    fn every_unit_links_the_sample_title_to_its_pinned_text() {
        let html = state_inventory(|| ().into_any()).to_html();
        let sources: Vec<serde_json::Value> =
            serde_json::from_str(include_str!("../manifests/state-sources.json")).unwrap();
        assert_eq!(sources.len(), 27);
        assert_eq!(html.matches("id=\"uf-").count(), sources.len());

        for source in sources {
            let uf = source["uf"].as_str().unwrap();
            let section = unit(&html, uf).replace("&amp;", "&").replace("<!>", "");
            let sample = &source["sample"];
            let title = sample["display_title"]
                .as_str()
                .or(sample["title"].as_str())
                .unwrap();
            let url = sample["url"].as_str().unwrap();
            let record = sample["record_url"].as_str().unwrap();
            let text_link = section.split("<a ").any(|anchor| {
                anchor.split_once("</a>").is_some_and(|(link, _)| {
                    link.contains(&format!("href=\"{url}\""))
                        && link.ends_with(&format!(">{title}"))
                })
            });
            assert!(text_link, "{uf}: {title} must open {url}");
            assert!(
                section.contains(&format!("href=\"{record}\"")),
                "{uf}: {record}"
            );
            assert!(section.contains(sample["sha256"].as_str().unwrap()), "{uf}");
            assert!(
                !section.contains("Pesquisa da fonte: Acesso bloqueado"),
                "{uf}"
            );

            for field in ["partial_inventory", "filtered_result"] {
                if let Some(subset) = source[field].as_object() {
                    let scope = subset["scope_pt"].as_str().unwrap();
                    let count = subset["count"].as_u64().unwrap();
                    let paragraph = section
                        .split("</p>")
                        .find(|p| p.contains(scope))
                        .unwrap_or_else(|| panic!("{uf}: missing {scope}"));
                    assert!(
                        paragraph.contains(&format!("{count} registros")),
                        "{uf}: {scope}"
                    );
                }
            }
        }
    }

    #[test]
    fn renders_registry_evidence_independently_of_served_coverage() {
        let html = state_inventory(|| "relatório local de teste".into_any()).to_html();
        let unit = |uf: &str| unit(&html, uf);
        assert!(unit("BA").contains("Secretaria de Desenvolvimento Urbano"));
        assert!(unit("BA").contains("2026-12-06"));
        assert!(unit("ES").contains("IDAF"));
        assert!(unit("ES").contains("Diretoria de Documentação e Informação"));
        assert!(unit("ES").contains("2026-12-06T04:58:02+00:00"));
        assert!(unit("AL").contains("2026-12-06T04:40:24.541505+00:00"));
        assert!(unit("AC").contains("Data da captura não registrada"));
        assert!(unit("MT").contains("IOMAT") && unit("MT").contains("2024-03-01"));
        assert!(unit("PA").contains("https://bancodeleis.alepa.pa.gov.br/api.php"));
        assert!(unit("AC").contains("coleta completa: 3736"));
        assert!(unit("RO").contains("coleta completa: 12506"));
        assert!(unit("RO").contains("Total informado pela fonte: 12506 registros"));
        assert!(unit("RO").contains("Publicação do inventário SAPL pendente"));
        assert!(unit("PA").contains("30515"));
        assert!(unit("SC").contains("Total da fonte não informado"));
        for (uf, total, metadata) in [("AL", 4068, 4067), ("RO", 12506, 12505)] {
            let row = unit(uf).replace("<!>", "");
            assert!(row.contains(&format!("coleta completa: {total}")));
            assert!(row.contains(&format!("{total} inventariados · 1 com texto integral · {metadata} somente com metadados")));
        }
        assert!(unit("RJ").contains("dezesseis páginas"));
        let pr = unit("PR").replace("<!>", "");
        assert!(pr.contains(
            "17724 inventariados · 1 com texto integral · 17722 somente com metadados · 1 com falha"
        ));
        assert!(unit("SP").contains("4141571c") && unit("SP").contains("36781"));
        assert!(unit("SP").contains("relatório local de teste"));
        assert_eq!(html.matches("relatório local de teste").count(), 1);
        assert!(unit("PE").contains("1997-12-29") && unit("PE").contains("1997-12-30"));
        assert!(unit("MG").contains("Total da fonte não informado"));
        assert!(unit("PE").contains("Secretaria da Fazenda de Pernambuco"));
    }
}
