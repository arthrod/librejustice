use leptos::prelude::*;
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
struct Inventory {
    distinct_acts: usize,
    raw_rows: usize,
    years: BTreeMap<String, AnnualList>,
}

#[derive(Deserialize)]
struct AnnualList {
    publisher_version: String,
    url: String,
    by_tier: BTreeMap<String, usize>,
}

#[derive(Deserialize)]
struct Acquisition {
    tiers: BTreeMap<String, Counts>,
}

#[derive(Deserialize)]
struct Counts {
    full_text: usize,
    metadata_only: usize,
    failed: usize,
}

#[derive(Deserialize)]
struct Searches {
    captured_utc: String,
    years: BTreeMap<String, Search>,
}

#[derive(Deserialize)]
struct Search {
    url: String,
    senate_type: String,
}

#[derive(Deserialize)]
struct Comparison {
    camara: usize,
    matched: Option<usize>,
    union: Option<usize>,
}

pub(super) fn federal_inventory() -> impl IntoView {
    let senate: Inventory =
        serde_json::from_str(include_str!("../inventories/federal/senate/summary.json"))
            .expect("checked Senate inventory");
    let acquisition: Acquisition = serde_json::from_str(include_str!(
        "../inventories/federal/senate/acquisition-summary.json"
    ))
    .expect("checked acquisition ledger");
    let searches: Searches =
        serde_json::from_str(include_str!("../inventories/federal/camara/sources.json"))
            .expect("checked Câmara receipts");
    let comparisons: BTreeMap<String, Comparison> = serde_json::from_str(include_str!(
        "../inventories/federal/camara/crosscheck.json"
    ))
    .expect("checked Câmara cross-check");

    let years = senate.years.keys().cloned().collect::<Vec<_>>().join(", ");
    let tier_rows = acquisition.tiers.into_iter().map(|(tier, counts)| {
        let listed = senate.years.values().map(|list| list.by_tier.get(&tier).copied().unwrap_or(0)).sum::<usize>();
        view! {
            <tr><th scope="row">{tier}</th><td>{listed}</td><td>{counts.full_text}</td>
                <td>{counts.metadata_only + counts.failed}</td><td>{counts.metadata_only}</td><td>{counts.failed}</td></tr>
        }
    }).collect_view();
    let annual_refs = senate
        .years
        .into_iter()
        .map(|(year, list)| {
            view! {
                <li><a class="underline" href=list.url>{year}" · lista do Senado Federal"</a>
                    " · versão do editor: "{list.publisher_version}</li>
            }
        })
        .collect_view();
    let mut paired_years = 0;
    let mut matched = 0;
    let mut union = 0;
    for pair in comparisons.values() {
        if let (Some(matches), Some(total)) = (pair.matched, pair.union) {
            paired_years += 1;
            matched += matches;
            union += total;
        }
    }
    let comparison_rows = searches
        .years
        .into_iter()
        .map(|(year, search)| {
            let counts = &comparisons[&year];
            let kind = match search.senate_type.as_str() {
                "LEI-n" => "Lei ordinária numerada",
                "LCP" => "Lei complementar",
                other => other,
            }
            .to_owned();
            let result = match (counts.matched, counts.union) {
                (Some(matched), Some(union)) => format!("{matched} de {union}"),
                _ => "Pendente — lista anual do Senado ausente".to_owned(),
            };
            view! {
                <tr><th scope="row"><a class="underline" href=search.url>{year}</a></th>
                    <td>{kind}</td><td>{counts.camara}</td><td>{result}</td></tr>
            }
        })
        .collect_view();

    view! {
        <section id="inventario-federal" aria-labelledby="titulo-inventario-federal"
                 class="mx-auto w-full max-w-4xl px-4 py-12">
            <h2 id="titulo-inventario-federal" class="font-sans text-3xl">"Inventário da legislação federal"</h2>
            <p class="mt-3">"Amostra de pesquisa do Senado Federal. Anos inventariados: "{years}"."</p>
            <p>{senate.raw_rows}" registros nas listas anuais correspondem a "{senate.distinct_acts}
                " atos distintos. O total federal desde 1889 e a cobertura do acervo servido ainda não foram medidos neste levantamento."</p>
            <p>"A: normas constitucionais, leis, decretos-leis e medidas provisórias. B: decretos numerados. C: demais atos."</p>
            <div class="overflow-x-auto"><table>
                <caption>"Atos por nível na amostra federal"</caption>
                <thead><tr><th>"Nível"</th><th>"Listados"</th><th>"Com texto"</th><th>"Sem texto"</th>
                    <th>"Apenas metadados"</th><th>"Falhas"</th></tr></thead>
                <tbody>{tier_rows}</tbody>
            </table></div>
            <p>"Apenas metadados indica que a amostra identifica o ato, mas não contém seu texto integral."</p>
            <p>"Metas de aquisição de texto pendentes: 99% no nível A e 98% no nível B."</p>
            <details><summary>"Listas oficiais e datas das versões do Senado"</summary><ul>{annual_refs}</ul></details>
            <h3 class="mt-6 font-semibold">"Conferência com a Câmara dos Deputados"</h3>
            <p>"Consultas oficiais da Câmara capturadas em "{searches.captured_utc}" (UTC). A conferência compara os atos de uma espécie por ano. Nos "{paired_years}
                " anos com listas comparáveis, "{matched}" de "{union}" atos constam em ambas as fontes. A conferência de todas as espécies permanece pendente."</p>
            <details><summary>"Consultas oficiais e resultados por ano"</summary>
                <div class="overflow-x-auto"><table>
                    <caption>"Correspondências entre Senado e Câmara por espécie de ato"</caption>
                    <thead><tr><th>"Consulta da Câmara"</th><th>"Espécie"</th><th>"Atos na Câmara"</th>
                        <th>"Presentes em ambas as fontes / distintos na união"</th></tr></thead>
                    <tbody>{comparison_rows}</tbody>
                </table></div>
            </details>
        </section>
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renders_frozen_tiers_and_publisher_specific_evidence() {
        let html = federal_inventory().to_html().replace("<!>", "");
        for row in [
            "<th scope=\"row\">A</th><td>2901</td><td>3</td><td>2898</td><td>2898</td><td>0</td>",
            "<th scope=\"row\">B</th><td>8244</td><td>0</td><td>8244</td><td>8244</td><td>0</td>",
            "<th scope=\"row\">C</th><td>3931</td><td>0</td><td>3931</td><td>3931</td><td>0</td>",
        ] {
            assert!(html.contains(row), "missing tier row {row}");
        }
        assert!(html.contains("1891, 1920, 1946, 1970, 1990, 2005, 2015, 2020, 2025"));
        let senate_ref = html
            .split("<li>")
            .find(|item| item.contains("lista?ano=1891"))
            .unwrap();
        assert!(
            senate_ref
                .split("</li>")
                .next()
                .unwrap()
                .contains("05/12/2026 03:48:13")
        );
        assert!(html.contains("2026-12-06"));
        let camara_row = html
            .split("<tr>")
            .find(|row| row.contains("ano=1988"))
            .unwrap();
        assert!(camara_row.contains("www.camara.leg.br"));
        assert!(
            camara_row
                .split("</tr>")
                .next()
                .unwrap()
                .contains("<td>2</td><td>Pendente")
        );
    }
}
