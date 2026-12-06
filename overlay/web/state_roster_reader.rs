//! Read the source roster from the same PostgreSQL generation as the reader.
use lj_api::state::AppState;
use lj_web::app::StateSourceReader;
use std::sync::Arc;

pub fn reader(state: AppState) -> StateSourceReader {
    StateSourceReader(Arc::new(move || {
        let state = state.clone();
        Box::pin(async move {
            read(&state).await.map_err(|error| {
                tracing::warn!(%error, "state source roster unavailable");
                "Leitura do acervo indisponível".to_owned()
            })
        })
    }))
}

async fn read(state: &AppState) -> anyhow::Result<Vec<String>> {
    let conn = state.pool.get().await?;
    let has_report: bool = conn
        .query_one(
            "SELECT to_regclass('public.jl_reader_state_sources') IS NOT NULL",
            &[],
        )
        .await?
        .get(0);
    if has_report {
        return Ok(conn
            .query(
                "SELECT source FROM public.jl_reader_state_sources ORDER BY source",
                &[],
            )
            .await?
            .iter()
            .map(|row| row.get(0))
            .collect());
    }
    // Older generations predate the roster report. Probe for one searchable
    // article per known source instead of aggregating a whole-corpus search.
    let sources: Vec<&str> = lj_dtos::brazilian_sources::entries()
        .filter_map(|(source, state, _)| (!state.is_empty()).then_some(source))
        .collect();
    let rows = conn
        .query(
            "SELECT source FROM unnest($1::text[]) AS candidates(source)
         WHERE EXISTS (
             SELECT 1 FROM legal_article a WHERE a.id @@@ paradedb.boolean(
                 must => ARRAY[paradedb.term('source', candidates.source),
                               paradedb.term('jurisdiction', 'BR'::text),
                               paradedb.term('searchable', true)]))",
            &[&sources],
        )
        .await?;
    Ok(rows.iter().map(|row| row.get(0)).collect())
}
