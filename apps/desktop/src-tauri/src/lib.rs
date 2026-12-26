//! Tauri shell for VectorForge.
//!
//! The shell owns the window and the Python sidecar lifecycle: it starts the
//! sidecar on launch, hands the UI its port and session token, and terminates
//! it on exit.

mod files;
mod integration;
mod sidecar;
mod update;

use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use tauri::{Emitter, Manager};
use tauri_plugin_opener::OpenerExt;

/// Values shared by the commands.
struct Shell {
    data_dir: PathBuf,
    /// The canvas has changes that are not saved yet.
    unsaved: AtomicBool,
    /// Last file written by `save_file`; the only one `show_saved_file` opens.
    saved_file: Mutex<Option<PathBuf>>,
}

type SidecarState<'a> = tauri::State<'a, Arc<sidecar::Sidecar>>;

/// Status, port and session token of the sidecar, for the UI to connect.
#[tauri::command]
fn sidecar_info(sidecar: SidecarState) -> sidecar::SidecarInfo {
    sidecar.info()
}

/// Start the sidecar again after it failed.
#[tauri::command]
async fn restart_sidecar(
    sidecar: SidecarState<'_>,
    shell: tauri::State<'_, Shell>,
) -> Result<(), String> {
    sidecar.start(shell.data_dir.clone());
    Ok(())
}

/// Ask GitHub whether a newer version exists.
#[tauri::command]
async fn check_update(
    app: tauri::AppHandle,
    shell: tauri::State<'_, Shell>,
) -> Result<update::Update, update::UpdateError> {
    update::check(&shell.data_dir, &app.package_info().version.to_string())
}

/// Download, verify and start the Windows installer, then close the app.
#[tauri::command]
async fn install_update(
    app: tauri::AppHandle,
    shell: tauri::State<'_, Shell>,
) -> Result<(), update::UpdateError> {
    let version = app.package_info().version.to_string();
    let installer = update::download(&shell.data_dir, &version)?;
    std::process::Command::new(installer)
        .spawn()
        .map_err(|error| update::UpdateError {
            code: "disk",
            detail: error.to_string(),
        })?;
    app.exit(0);
    Ok(())
}

/// Save a finished file; see `files.rs` for the limits.
#[tauri::command]
async fn save_file(
    window: tauri::Window,
    shell: tauri::State<'_, Shell>,
    name: String,
    extension: String,
    data: String,
    title: String,
    ask: bool,
) -> Result<Option<String>, String> {
    let saved = files::save(&window, &name, &extension, &data, &title, ask)?;
    if let (Some(path), Ok(mut last)) = (&saved, shell.saved_file.lock()) {
        *last = Some(path.clone());
    }
    Ok(saved.map(|path| path.to_string_lossy().into_owned()))
}

/// Show the file saved last in the file manager.
#[tauri::command]
fn show_saved_file(app: tauri::AppHandle, shell: tauri::State<Shell>) -> Result<(), String> {
    let path = shell.saved_file.lock().ok().and_then(|last| last.clone());
    let path = path.ok_or("nothing has been saved yet")?;
    app.opener()
        .reveal_item_in_dir(path)
        .map_err(|error| error.to_string())
}

/// Open one of a few fixed places; the window cannot pass its own address.
#[tauri::command]
fn open_place(
    app: tauri::AppHandle,
    shell: tauri::State<Shell>,
    place: String,
) -> Result<(), String> {
    let opener = app.opener();
    let web = |url: String| opener.open_url(url, None::<&str>);
    match place.as_str() {
        "releases" => web(update::releases_page()),
        "help" => web("https://github.com/DracieVajko/VectorForge#readme".into()),
        "ocr" => web("https://tesseract-ocr.github.io/tessdoc/Installation.html".into()),
        "data" => opener.open_path(shell.data_dir.to_string_lossy(), None::<&str>),
        _ => return Err(format!("unknown place {place:?}")),
    }
    .map_err(|error| error.to_string())
}

/// Colour of the title bar: "light", "dark" or anything else for the system's.
#[tauri::command]
fn set_window_theme(window: tauri::Window, theme: String) -> Result<(), String> {
    let theme = match theme.as_str() {
        "light" => Some(tauri::Theme::Light),
        "dark" => Some(tauri::Theme::Dark),
        _ => None,
    };
    window.set_theme(theme).map_err(|error| error.to_string())
}

/// The window reports unsaved changes, so closing it can ask first.
#[tauri::command]
fn set_unsaved(shell: tauri::State<Shell>, unsaved: bool) {
    shell.unsaved.store(unsaved, Ordering::Relaxed);
}

/// Close the app; the user has already answered the question.
#[tauri::command]
fn close_app(app: tauri::AppHandle) {
    app.exit(0);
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
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            // One app data root for the shell log, sidecar temp files, models
            // and projects; the sidecar inherits it through an env variable.
            let data_dir = user_data_dir(app.handle());
            integration::maintain_launch_integration(Some(&data_dir));
            let sidecar = Arc::new(sidecar::Sidecar::new());
            sidecar.start(data_dir.clone());
            app.manage(sidecar);
            app.manage(Shell {
                data_dir,
                unsaved: AtomicBool::new(false),
                saved_file: Mutex::new(None),
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                // Ask once. A second click always closes, even if the page hangs.
                let shell = window.state::<Shell>();
                if shell.unsaved.swap(false, Ordering::Relaxed)
                    && window.emit("close-requested", ()).is_ok()
                {
                    api.prevent_close();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            sidecar_info,
            restart_sidecar,
            check_update,
            install_update,
            save_file,
            show_saved_file,
            open_place,
            set_window_theme,
            set_unsaved,
            close_app,
            integration_status,
            set_search_registration,
            set_start_at_login
        ])
        .build(tauri::generate_context!())
        .expect("error while building the VectorForge desktop application");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            app_handle.state::<Arc<sidecar::Sidecar>>().shutdown();
        }
    });
}
