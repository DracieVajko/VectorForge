//! Tauri shell for VectorForge.
//!
//! The shell owns the window and the Python sidecar lifecycle: it starts the
//! sidecar on launch, hands the UI its port and session token, and terminates
//! it on exit.

mod integration;
mod sidecar;

use std::path::PathBuf;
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

/// Reported state of the OS search and start-at-login entries.
#[tauri::command]
fn integration_status() -> integration::IntegrationStatus {
    integration::integration_status()
}

/// Register or remove the Start Menu / Applications / launcher entry for the app.
#[tauri::command]
fn set_search_registration(enabled: bool) -> Result<integration::IntegrationStatus, String> {
    integration::set_search_registration(enabled)
}

/// Enable or remove the start-at-login entry for the current user.
#[tauri::command]
fn set_start_at_login(enabled: bool) -> Result<integration::IntegrationStatus, String> {
    integration::set_start_at_login(enabled)
}

/// Per-user data root shared by the shell, sidecar, projects and models.
///
/// Uses the same human-readable layout as `backend/app/paths.py` instead of
/// Tauri's identifier-based default, so a source checkout and the installed
/// app see the same projects and models on every OS.
fn user_data_dir(app: &tauri::AppHandle) -> PathBuf {
    default_user_data_dir().unwrap_or_else(|| {
        app.path()
            .app_data_dir()
            .unwrap_or_else(|_| std::env::temp_dir().join("VectorForge"))
    })
}

#[cfg(windows)]
fn default_user_data_dir() -> Option<PathBuf> {
    non_empty_env("LOCALAPPDATA")
        .or_else(|| non_empty_env("USERPROFILE").map(|home| home.join("AppData").join("Local")))
        .map(|base| base.join("VectorForge"))
}

#[cfg(target_os = "macos")]
fn default_user_data_dir() -> Option<PathBuf> {
    non_empty_env("HOME").map(|home| {
        home.join("Library")
            .join("Application Support")
            .join("VectorForge")
    })
}

#[cfg(all(unix, not(target_os = "macos")))]
fn default_user_data_dir() -> Option<PathBuf> {
    non_empty_env("XDG_DATA_HOME")
        .or_else(|| non_empty_env("HOME").map(|home| home.join(".local").join("share")))
        .map(|base| base.join("VectorForge"))
}

#[cfg(not(any(windows, target_os = "macos", unix)))]
fn default_user_data_dir() -> Option<PathBuf> {
    None
}

fn non_empty_env(name: &str) -> Option<PathBuf> {
    std::env::var_os(name)
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            // One app data root for the shell log, sidecar temp files, models
            // and projects; the sidecar inherits it through an env variable.
            let data_dir = user_data_dir(app.handle());
            integration::maintain_launch_integration(Some(&data_dir));
            let data_dir = Some(data_dir);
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
        .invoke_handler(tauri::generate_handler![
            sidecar_info,
            integration_status,
            set_search_registration,
            set_start_at_login
        ])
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
