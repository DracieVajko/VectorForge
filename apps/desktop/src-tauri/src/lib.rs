//! Tauri shell for VectorForge.
//!
//! The shell owns the window and the Python sidecar lifecycle: it starts the
//! sidecar on launch, hands the UI its port and session token, and terminates
//! it on exit.

mod sidecar;

use tauri::Manager;

/// Port and session token of the running sidecar, for the UI to connect.
#[tauri::command]
fn sidecar_info(state: tauri::State<'_, sidecar::SidecarHandle>) -> serde_json::Value {
    serde_json::json!({ "port": state.port, "token": state.token })
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            match sidecar::start_dev_sidecar() {
                Some(handle) => {
                    println!(
                        "VectorForge sidecar running on 127.0.0.1:{}",
                        handle.port
                    );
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
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::Destroyed) {
                if let Some(handle) = window.app_handle().try_state::<sidecar::SidecarHandle>() {
                    handle.shutdown();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![sidecar_info])
        .run(tauri::generate_context!())
        .expect("error while running the VectorForge desktop application");
}
