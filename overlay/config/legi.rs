//! Brazilian reader defaults for the public and MCP counted norm searches.
pub use crate::upstream_legi::*;

/// The connector has no place argument. Give an unscoped article search the
/// same reader as the web search while preserving an explicit corpus.
#[allow(clippy::too_many_arguments)]
pub async fn search_textes_counted(
    state: &crate::state::AppState,
    q: &str,
    code: Option<&str>,
    places: &[String],
    jurisdictions: &[String],
    source: Option<&str>,
    scope: Option<&str>,
    at: Option<chrono::NaiveDate>,
    valid_from: Option<chrono::NaiveDate>,
    limit: i64,
    offset: i64,
    mode: lj_dtos::SearchMode,
    caller: crate::usage::Caller,
    budget_key: Option<&crate::ratelimit::CallerKey>,
) -> crate::error::Result<lj_dtos::ArticleSearchResponse> {
    let default = crate::routes::default_norm_search_place(places, jurisdictions, code);
    let places = default.as_ref().map(std::slice::from_ref).unwrap_or(places);
    crate::upstream_legi::search_textes_counted(
        state,
        q,
        code,
        places,
        jurisdictions,
        source,
        scope,
        at,
        valid_from,
        limit,
        offset,
        mode,
        caller,
        budget_key,
    )
    .await
}
