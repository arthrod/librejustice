use leptos::prelude::*;

#[path = "federal_inventory.rs"]
mod federal_inventory;
#[path = "state_inventory.rs"]
mod state_inventory;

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

#[component]
fn SaoPauloCoverage() -> impl IntoView {
    let report = Resource::new_blocking(|| (), |_| state_coverage());
    view! {
        <h3 class="mt-3 font-semibold">"Cobertura do arquivo servido"</h3>
        <Suspense fallback=|| view! { <p>"Carregando cobertura…"</p> }>
            {move || Suspend::new(async move {
                match report.await {
                    Ok(Some(html)) => view! { <div inner_html=html /> }.into_any(),
                    _ => view! { <p>"Níveis A, B e C — relatório temporariamente indisponível."</p> }.into_any(),
                }
            })}
        </Suspense>
    }
}

#[component]
pub fn SourcesPage() -> impl IntoView {
    view! {
        {federal_inventory::federal_inventory()}
        {state_inventory::state_inventory(|| view! { <SaoPauloCoverage/> }.into_any())}
        <crate::pages::SourcesPage />
    }
}
