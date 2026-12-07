//! Tauri shell for VectorForge.
//!
//! The shell owns the window and the Python sidecar lifecycle. Sidecar
//! supervision, IPC commands and the per-session auth token are Phase 0
//! follow-up work (see docs/04 and docs/15).

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running the VectorForge desktop application");
}
