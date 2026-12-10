//! Tauri shell for VectorForge.
//!
//! The shell owns the window and the Python sidecar lifecycle: it starts the
//! sidecar on launch, hands the UI its port and session token, and terminates
//! it on exit.

mod sidecar;

use tauri::Manager;

/// Port and session token of the running sidecar, for the UI to connect.
///
/// Returns `null` while the sidecar is starting or when it could not start,
/// so the UI can wait instead of treating it as a fatal error.
#[tauri::command]
fn sidecar_info(app: tauri::AppHandle) -> Option<serde_json::Value> {
    app.try_state::<sidecar::SidecarHandle>()
        .map(|state| serde_json::json!({ "port": state.port, "token": state.token }))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            // One app data root for the shell log, sidecar temp files, models
            // and projects; the sidecar inherits it through an env variable.
            let data_dir = app.path().app_data_dir().ok();
            match sidecar::start_sidecar(data_dir.as_deref()) {
                Some(handle) => {
                    println!("VectorForge sidecar running on 127.0.0.1:{}", handle.port);
                    app.manage(handle);
                }
                None => {
                    eprintln!(
                        "VectorForge sidecar could not be started; the UI runs in offline mode"
                    );
                }
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![sidecar_info])
        .build(tauri::generate_context!())
        .expect("error while building the VectorForge desktop application");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            if let Some(handle) = app_handle.try_state::<sidecar::SidecarHandle>() {
                handle.shutdown();
            }
        }
    });
}
