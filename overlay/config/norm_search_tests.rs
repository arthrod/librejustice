use super::*;
use std::sync::{Arc, Mutex};
use tracing::{field, span, Instrument, Subscriber};
use tracing_subscriber::{layer::Context, prelude::*, Layer};

/// Observe the filters the counted engine actually receives, before it asks
/// for a database connection.
#[derive(Clone, Default)]
struct SearchFilters(Arc<Mutex<Vec<serde_json::Value>>>);

impl field::Visit for SearchFilters {
    fn record_debug(&mut self, _: &field::Field, _: &dyn std::fmt::Debug) {}

    fn record_str(&mut self, field: &field::Field, value: &str) {
        if field.name() == "librejustice.search.filters" {
            self.0
                .lock()
                .unwrap()
                .push(serde_json::from_str(value).unwrap());
        }
    }
}

impl<S: Subscriber> Layer<S> for SearchFilters {
    fn on_record(&self, _: &span::Id, values: &span::Record<'_>, _: Context<'_, S>) {
        values.record(&mut self.clone());
    }
}

#[tokio::test]
async fn posted_norm_search_preserves_the_reader_place_at_the_engine() {
    let filters = SearchFilters::default();
    let subscriber = tracing_subscriber::registry().with(filters.clone());
    let _guard = tracing::subscriber::set_default(subscriber);
    let mut settings = crate::config::Settings::from_env().unwrap();
    settings.embed_backend = "dummy".into();
    let pool = lj_pg::db::build_pool("postgresql://localhost/test", 1).unwrap();
    pool.close();
    let state = AppState::build(Arc::new(settings), pool);

    for body in [
        r#"{"query":"proteção de dados"}"#,
        r#"{"query":"proteção de dados","jurisdiction":"FR","as_of":"2024-07-31"}"#,
        r#"{"query":"","as_of":"2024-07-31"}"#,
    ] {
        let result = search_textes_public_post_endpoint(
            State(state.clone()),
            OptionalUser(None),
            HeaderMap::new(),
            axum::body::Bytes::from(body),
        )
        .instrument(tracing::info_span!(
            "request",
            librejustice.search.filters = field::Empty
        ))
        .await;
        assert!(
            result.is_err(),
            "closed pool must stop after recording filters"
        );
    }
    let expected_reader = if lj_dtos::BRAZIL_OVERLAY {
        serde_json::json!({"place":["BR"]})
    } else {
        serde_json::json!({})
    };
    assert_eq!(
        *filters.0.lock().unwrap(),
        [
            expected_reader,
            serde_json::json!({"jurisdiction":["FR"], "date":"2024-07-31"}),
            serde_json::json!({"date":"2024-07-31"}),
        ]
    );
}
