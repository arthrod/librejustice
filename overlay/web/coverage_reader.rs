//! Generate once per mounted generation. Concurrent requests share the same run.
use lj_web::app::CoverageFuture;
use std::fs::{File, Metadata};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use tokio::sync::Mutex;

type FileId = (u64, u64, u64, i64, i64);
type Generation = Option<FileId>;
static CACHE: Mutex<Option<(Generation, String)>> = Mutex::const_new(None);

fn file_id(m: Metadata) -> FileId {
    (m.dev(), m.ino(), m.len(), m.ctime(), m.ctime_nsec())
}

fn generation(path: &Path) -> std::io::Result<Generation> {
    match path.metadata() {
        Ok(m) => Ok(Some(file_id(m))),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e),
    }
}

pub fn read() -> CoverageFuture {
    Box::pin(async {
        let root = std::env::var_os("JL_OVERLAY_STORE_DIR")?;
        let path = PathBuf::from(root).join("sp_estadual.jsonl");
        let mut cached = CACHE.lock().await;
        let before = generation(&path).ok()?;
        if let Some((key, html)) = cached.as_ref() {
            if *key == before {
                return Some(html.clone());
            }
        }
        let mut command = tokio::process::Command::new("python3");
        command.args(["-m", "overlay.ci.state_tier_coverage", "--sp-html"]);
        if before.is_some() {
            // Pin the inode even if the publisher swaps the path and rolls it back.
            let file = File::open(&path).ok()?;
            if Some(file_id(file.metadata().ok()?)) != before {
                return None;
            }
            command.arg("/dev/stdin").stdin(file);
        }
        let output = command.kill_on_drop(true).output().await.ok()?;
        if !output.status.success() {
            tracing::warn!(error = %String::from_utf8_lossy(&output.stderr), "state coverage generation failed");
            return None;
        }
        if generation(&path).ok()? != before {
            return None;
        }
        let html = String::from_utf8(output.stdout).ok()?;
        *cached = Some((before, html.clone()));
        Some(html)
    })
}
