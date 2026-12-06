use leptos::prelude::*;

#[server]
async fn state_coverage() -> Result<Option<String>, ServerFnError> {
    if let Some(response) = use_context::<leptos_axum::ResponseOptions>() {
        response.insert_header(
            axum::http::header::CACHE_CONTROL,
            axum::http::HeaderValue::from_static("no-store"),
        );
    }
    match use_context::<super::CoverageReader>() {
        Some(reader) => Ok(reader().await),
        None => Ok(None),
    }
}

#[derive(serde::Deserialize)]
struct Unit {
    uf: String,
    publisher: String,
}

fn unavailable() -> impl IntoView {
    let units: Vec<Unit> = serde_json::from_str(include_str!("../manifests/state-sources.json"))
        .expect("checked state source registry");
    units
        .into_iter()
        .map(|unit| {
            let message = if unit.uf == "SP" {
                "Níveis A, B e C — relatório temporariamente indisponível."
            } else {
                "Níveis A, B e C — cobertura pendente."
            };
            let anchor = format!("uf-{}", unit.uf);
            view! {
                <section id=anchor class="mt-6">
                    <h2 class="font-semibold">{unit.uf}" · "{unit.publisher}</h2><p>{message}</p>
                </section>
            }
        })
        .collect_view()
}

#[component]
pub fn SourcesPage() -> impl IntoView {
    let report = Resource::new_blocking(|| (), |_| state_coverage());
    view! {
        <section aria-labelledby="cobertura-estadual" class="mx-auto w-full max-w-4xl px-4 py-12">
            <h2 id="cobertura-estadual" class="font-sans text-3xl">"Cobertura da legislação estadual"</h2>
            <p class="mt-3">"Atos listados pelos órgãos oficiais e disponibilidade de texto no acervo."</p>
            <Suspense fallback=|| view! { <p>"Carregando cobertura…"</p> }>
                {move || Suspend::new(async move {
                    match report.await {
                        Ok(Some(html)) => view! { <div inner_html=html /> }.into_any(),
                        _ => unavailable().into_any(),
                    }
                })}
            </Suspense>
        </section>
        <crate::pages::SourcesPage />
    }
}
