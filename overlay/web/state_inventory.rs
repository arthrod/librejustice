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
    access_request_id: Option<String>,
    count: Option<u64>,
    sample: Option<Sample>,
    legislation_publisher: Option<String>,
    text_publisher: Option<String>,
    partial_inventory: Option<Subset>,
    filtered_result: Option<Subset>,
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
    observed_at: Option<String>,
}

#[derive(Deserialize)]
struct Sample {
    title: String,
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
struct Sapl {
    status: String,
    uf: String,
    unique_ids: u64,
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
        include_str!("../inventories/sapl/ro/report.json"),
    ]
    .map(|raw| serde_json::from_str::<Sapl>(raw).expect("checked SAPL inventory"));
    let sections = units.into_iter().map(|unit| {
        let status = match unit.status {
            Status::Sampled => "Amostra capturada",
            Status::Blocked => "Acesso bloqueado",
            Status::Unverified => "Verificação pendente",
        };
        let probes = unit.probe.unwrap_or_default();
        let (official, label) = match (unit.enumeration, unit.enumeration_documentation) {
            (Some(url), _) => (Some(url), "Consulta oficial"),
            (None, Some(url)) => (Some(url), "Documentação oficial"),
            _ => (probes.first().map(|probe| probe.url.clone()), "Portal consultado"),
        };
        let observation = probes.into_iter().filter_map(|p| Some((p.observed_at?, p.url))).max()
            .map(|(date, url)| view! { <p>{source_link(url, "Última tentativa de consulta registrada")}" · "{date}</p> });
        let access = unit.access_request_id.and_then(|id| access_requests.iter().find(|r| r.id == id && r.status == "sent"))
            .map(|r| view! { <p>"Solicitação de acesso enviada a "{source_link(r.contact_source.clone(), r.publisher.clone())}" em "{r.sent_date_utc.clone()}" (UTC)."</p> });
        let total = unit.count.map(|count| format!("Total informado pela fonte: {count} registros."))
            .unwrap_or_else(|| "Total da fonte não informado.".into());
        let collected = sapl_reports.iter().find(|r| r.uf.eq_ignore_ascii_case(&unit.uf))
            .map(|r| {
                let scope = if r.status == "complete" { "completa" } else { "parcial" };
                format!(" Identificadores distintos na coleta {scope}: {}.", r.unique_ids)
            });
        let sample = unit.sample.map(|sample| {
            let publisher = sample.publisher.or(unit.text_publisher).or(unit.legislation_publisher)
                .unwrap_or_else(|| unit.publisher.clone());
            let text = (sample.url != sample.record_url).then(|| source_link(sample.url, "Texto na fonte"));
            let capture = captured(sample.fetched_at)
                .map(IntoAny::into_any).unwrap_or_else(|| " · Data da captura não registrada".into_any());
            view! {
                <p>"Amostra: "{source_link(sample.record_url, sample.title)}" · "{publisher}{capture}</p>
                <p>{sample.law_date.map(|d| format!("Data do ato: {d}. "))}
                    {sample.publication_date.map(|d| format!("Publicação: {d}. "))}{text}</p>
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
                <p>"Pesquisa da fonte: "{status}" · "{official.map(|url| source_link(url,label))}</p>{observation}
                <p>{total}{collected}</p>
                {unit.partial_inventory.map(subset_view)}{unit.filtered_result.map(subset_view)}
                {sample}
                {access}
                {coverage}
            </section>
        }
    }).collect_view();
    view! {
        <section aria-labelledby="cobertura-estadual" class="mx-auto w-full max-w-4xl px-4 py-12">
            <h2 id="cobertura-estadual" class="font-sans text-3xl">"Cobertura da legislação estadual"</h2>
            <p class="mt-3">"Os totais e as amostras descrevem as fontes oficiais consultadas. A disponibilidade de texto no acervo depende da reconciliação com o arquivo servido."</p>
            {sections}
        </section>
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn renders_registry_evidence_independently_of_served_coverage() {
        let html = state_inventory(|| ().into_any()).to_html();
        assert_eq!(html.matches("id=\"uf-").count(), 27);
        let unit = |uf: &str| {
            html.split_once(&format!("id=\"uf-{uf}\""))
                .unwrap()
                .1
                .split_once("</section>")
                .unwrap()
                .0
        };
        assert!(unit("BA").contains("Secretaria de Desenvolvimento Urbano"));
        assert!(unit("BA").contains("2026-12-06"));
        assert!(unit("ES").contains("Acesso bloqueado"));
        assert!(unit("AC").contains("Data da captura não registrada"));
        assert!(unit("MT").contains("2026-12-06") && unit("MT").contains("gerar-pdf-redacao"));
        assert!(unit("ES").contains("Diretoria de Documentação e Informação"));
        assert!(unit("PA").contains("https://bancodeleis.alepa.pa.gov.br/api.php"));
        assert!(unit("RO").contains("Verificação pendente"));
        assert!(unit("AC").contains("coleta completa: 3736"));
        assert!(unit("RO").contains("coleta parcial"));
        assert!(unit("RO").contains("500") && unit("RO").contains("12506"));
        assert!(unit("PR").contains("415") && unit("PR").contains("2024"));
        assert!(unit("PA").contains("30515"));
        assert!(unit("SC").contains("419") && unit("SC").contains("Total da fonte não informado"));
        assert!(unit("SP").contains("4141571c") && unit("SP").contains("36781"));
        assert!(unit("PE").contains("1997-12-29") && unit("PE").contains("1997-12-30"));
        assert!(unit("MG").contains("Total da fonte não informado"));
        assert!(unit("PE").contains("Secretaria da Fazenda de Pernambuco"));
    }
}
