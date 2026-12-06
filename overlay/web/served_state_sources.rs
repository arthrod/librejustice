use leptos::prelude::*;

#[cfg(feature = "ssr")]
type StateSourceFuture =
    std::pin::Pin<Box<dyn std::future::Future<Output = Result<Vec<String>, String>> + Send>>;

#[cfg(feature = "ssr")]
#[derive(Clone)]
pub struct StateSourceReader(pub std::sync::Arc<dyn Fn() -> StateSourceFuture + Send + Sync>);

#[server]
pub async fn served_state_sources() -> Result<Vec<String>, ServerFnError> {
    if !lj_dtos::BRAZIL_OVERLAY {
        return Ok(Vec::new());
    }
    let reader = use_context::<StateSourceReader>()
        .ok_or_else(|| ServerFnError::new("Leitura do acervo indisponível"))?;
    (reader.0)().await.map_err(ServerFnError::new)
}
