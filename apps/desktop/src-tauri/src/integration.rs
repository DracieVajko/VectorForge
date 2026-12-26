//! Operating-system integration for the desktop app.
//!
//! Two user-facing entry points live here:
//!
//! - **System search registration**: a Start Menu shortcut on Windows, an
//!   alias in `~/Applications` plus Launch Services registration on macOS, or
//!   an XDG `.desktop` entry on Linux, so typing "VectorForge" finds and opens
//!   the app.
//! - **Start at login**: a Startup folder shortcut on Windows, a LaunchAgent
//!   plist on macOS, or an XDG autostart entry on Linux. Each entry is named
//!   after the app so it shows up under its own name in the OS startup list.
//!
//! Packaged builds register themselves in system search on first launch unless
//! the user later turns the setting off; the startup entry is always opt-in.

use serde::Serialize;
use std::path::{Path, PathBuf};

#[allow(dead_code)]
const APP_NAME: &str = "VectorForge";
#[allow(dead_code)]
const APP_ID: &str = "dev.vectorforge.desktop";
#[allow(dead_code)]
const APP_DESCRIPTION: &str = "Turns pictures into editable vector graphics";

/// State returned to the Settings dialog.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct IntegrationStatus {
    pub platform: String,
    pub executable: String,
    pub search_registered: bool,
    /// Where the search entry lives (or will be created).
    pub search_entry: Option<String>,
    pub search_supported: bool,
    /// The entry is managed by an installer/system package, not by this toggle.
    pub search_managed: bool,
    pub search_note: Option<String>,
    pub startup_enabled: bool,
    /// Where the startup entry lives (or will be created).
    pub startup_entry: Option<String>,
    pub startup_supported: bool,
}

/// Read the current integration state without changing anything.
pub fn integration_status() -> IntegrationStatus {
    match std::env::current_exe() {
        Ok(exe) => platform_status(&exe),
        Err(error) => IntegrationStatus {
            platform: std::env::consts::OS.to_string(),
            executable: String::new(),
            search_registered: false,
            search_entry: None,
            search_supported: false,
            search_managed: false,
            search_note: Some(format!("Cannot locate the VectorForge executable: {error}")),
            startup_enabled: false,
            startup_entry: None,
            startup_supported: false,
        },
    }
}

/// Enable or remove the system search entry for the current executable.
pub fn set_search_registration(enabled: bool) -> Result<IntegrationStatus, String> {
    let exe = current_executable()?;
    set_search_enabled(&exe, enabled)?;
    Ok(platform_status(&exe))
}

/// Enable or remove the start-at-login entry for the current executable.
pub fn set_start_at_login(enabled: bool) -> Result<IntegrationStatus, String> {
    let exe = current_executable()?;
    set_startup_enabled(&exe, enabled)?;
    Ok(platform_status(&exe))
}

/// First-launch repair for packaged builds.
///
/// Installed packages normally create the launcher entry themselves, but
/// portable builds and AppImages do not. This runs once per data directory
/// (tracked by a marker file) and never re-adds an entry the user removed
/// later in Settings.
pub fn maintain_launch_integration(data_dir: Option<&Path>) {
    if cfg!(debug_assertions) {
        return;
    }
    let Some(directory) = data_dir else {
        return;
    };
    let Ok(exe) = std::env::current_exe() else {
        return;
    };
    // Entries the user kept must survive moving or reinstalling the app.
    let repair_exe = exe.clone();
    std::thread::spawn(move || {
        if let Err(error) = repair_stale_entries(&repair_exe) {
            eprintln!("VectorForge: could not repair a launcher entry: {error}");
        }
    });
    let marker = directory.join("system-integration.json");
    if marker.is_file() {
        return;
    }
    let status = platform_status(&exe);
    if !status.search_supported {
        return;
    }
    if !status.search_registered && !status.search_managed {
        if let Err(error) = set_search_enabled(&exe, true) {
            eprintln!("VectorForge: could not register in system search: {error}");
            return;
        }
    }
    if std::fs::create_dir_all(directory).is_ok() {
        let _ = std::fs::write(&marker, "{\"searchRegistrationInitialized\":true}\n");
    }
}

fn current_executable() -> Result<PathBuf, String> {
    std::env::current_exe()
        .map_err(|error| format!("Cannot locate the VectorForge executable: {error}"))
}

fn non_empty_env(name: &str) -> Option<PathBuf> {
    std::env::var_os(name)
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
}

fn path_string(path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

// ---------------------------------------------------------------------------
// Windows: Start Menu shortcut + Startup folder shortcut
// ---------------------------------------------------------------------------

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[cfg(windows)]
fn start_menu_programs() -> Option<PathBuf> {
    non_empty_env("APPDATA").map(|base| {
        base.join("Microsoft")
            .join("Windows")
            .join("Start Menu")
            .join("Programs")
    })
}

#[cfg(windows)]
fn user_search_shortcut() -> Option<PathBuf> {
    start_menu_programs().map(|programs| programs.join(format!("{APP_NAME}.lnk")))
}

#[cfg(windows)]
fn common_search_shortcut() -> Option<PathBuf> {
    non_empty_env("ProgramData").map(|base| {
        base.join("Microsoft")
            .join("Windows")
            .join("Start Menu")
            .join("Programs")
            .join(format!("{APP_NAME}.lnk"))
    })
}

#[cfg(windows)]
fn startup_shortcut() -> Option<PathBuf> {
    start_menu_programs().map(|programs| programs.join("Startup").join(format!("{APP_NAME}.lnk")))
}

/// Absolute path of a Windows system tool, so a file with the same name next to
/// the app or on PATH is never run instead.
#[cfg(windows)]
fn system_tool(relative: &str) -> PathBuf {
    non_empty_env("SystemRoot")
        .unwrap_or_else(|| PathBuf::from(r"C:\Windows"))
        .join("System32")
        .join(relative)
}

#[cfg(windows)]
fn powershell(script: &str) -> std::process::Command {
    use std::os::windows::process::CommandExt;

    let mut command =
        std::process::Command::new(system_tool(r"WindowsPowerShell\v1.0\powershell.exe"));
    command
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .stdin(std::process::Stdio::null())
        .creation_flags(CREATE_NO_WINDOW);
    command
}

/// Whether the shortcut's target no longer exists.
#[cfg(windows)]
fn shortcut_is_dead(link: &Path) -> bool {
    const SCRIPT: &str = r#"
$ErrorActionPreference = 'Stop'
$folder = (New-Object -ComObject Shell.Application).NameSpace((Split-Path -LiteralPath $env:VF_LNK_PATH))
$target = $folder.ParseName((Split-Path -Leaf $env:VF_LNK_PATH)).GetLink.Path
if ($target -and -not (Test-Path -LiteralPath $target)) { 'dead' }
"#;
    powershell(SCRIPT)
        .env("VF_LNK_PATH", link)
        .output()
        .is_ok_and(|output| {
            output.status.success() && String::from_utf8_lossy(&output.stdout).trim() == "dead"
        })
}

/// Point existing shortcuts at this executable when their old target is gone.
/// Entries that still work, or that the user removed, are left alone.
#[cfg(windows)]
fn repair_stale_entries(exe: &Path) -> Result<(), String> {
    for link in [user_search_shortcut(), startup_shortcut()]
        .into_iter()
        .flatten()
    {
        if link.is_file() && shortcut_is_dead(&link) {
            create_shortcut(&link, exe, APP_DESCRIPTION)?;
        }
    }
    Ok(())
}

/// Where Task Manager and Settings store the on/off switch of Startup folder
/// shortcuts. A missing value means the entry is on.
#[cfg(windows)]
const STARTUP_APPROVED_KEY: &str =
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder";

#[cfg(windows)]
fn startup_approval(action: &str, extra: &[&str]) -> Option<String> {
    use std::os::windows::process::CommandExt;

    let output = std::process::Command::new(system_tool("reg.exe"))
        .args([action, STARTUP_APPROVED_KEY, "/v"])
        .arg(format!("{APP_NAME}.lnk"))
        .args(extra)
        .stdin(std::process::Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .ok()?;
    output
        .status
        .success()
        .then(|| String::from_utf8_lossy(&output.stdout).into_owned())
}

/// Parse `reg query` output: an odd first byte means the entry is disabled.
#[cfg(any(windows, test))]
fn startup_value_is_disabled(output: &str) -> bool {
    output
        .split_once("REG_BINARY")
        .and_then(|(_, data)| data.trim_start().get(..2))
        .and_then(|byte| u8::from_str_radix(byte, 16).ok())
        .is_some_and(|byte| byte & 1 == 1)
}

#[cfg(windows)]
fn startup_disabled_by_windows() -> bool {
    startup_approval("query", &[]).is_some_and(|output| startup_value_is_disabled(&output))
}

#[cfg(windows)]
fn create_shortcut(link: &Path, target: &Path, description: &str) -> Result<(), String> {
    let Some(parent) = link.parent() else {
        return Err(format!("Invalid shortcut path: {}", link.display()));
    };
    std::fs::create_dir_all(parent)
        .map_err(|error| format!("Cannot create {}: {error}", parent.display()))?;
    let working_dir = target.parent().unwrap_or_else(|| Path::new(""));
    // Shell.Application, unlike WScript.Shell, keeps letters outside the ANSI
    // code page, so user names such as "Ľuboš" work.
    const SCRIPT: &str = r#"
$ErrorActionPreference = 'Stop'
[IO.File]::WriteAllBytes($env:VF_LNK_PATH, [byte[]]@())
$folder = (New-Object -ComObject Shell.Application).NameSpace((Split-Path -LiteralPath $env:VF_LNK_PATH))
$link = $folder.ParseName((Split-Path -Leaf $env:VF_LNK_PATH)).GetLink
$link.Path = $env:VF_LNK_TARGET
$link.WorkingDirectory = $env:VF_LNK_WORKDIR
$link.Description = $env:VF_LNK_DESC
$link.SetIconLocation($env:VF_LNK_TARGET, 0)
$link.ShowCommand = 1
$link.Save()
# Windows may store the long form of a short 8.3 path, so look for the file.
if (-not $link.Path -or -not (Test-Path -LiteralPath $link.Path)) { throw 'The shortcut target was not saved' }
"#;
    let output = powershell(SCRIPT)
        .env("VF_LNK_PATH", link)
        .env("VF_LNK_TARGET", target)
        .env("VF_LNK_WORKDIR", working_dir)
        .env("VF_LNK_DESC", description)
        .output()
        .map_err(|error| {
            format!(
                "Cannot run PowerShell to create {}: {error}",
                link.display()
            )
        })?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let stderr = stderr.trim();
        return Err(format!(
            "Could not create {}: {}",
            link.display(),
            if stderr.is_empty() {
                "PowerShell failed"
            } else {
                stderr
            }
        ));
    }
    if !link.is_file() {
        return Err(format!("Shortcut {} was not created", link.display()));
    }
    Ok(())
}

#[cfg(windows)]
fn platform_status(exe: &Path) -> IntegrationStatus {
    let user_shortcut = user_search_shortcut();
    let common_shortcut = common_search_shortcut().filter(|path| path.is_file());
    let (search_registered, search_entry, search_managed) =
        if let Some(user) = user_shortcut.as_ref().filter(|path| path.is_file()) {
            (true, Some(user.clone()), false)
        } else if let Some(common) = common_shortcut {
            (true, Some(common), true)
        } else {
            (false, user_shortcut.clone(), false)
        };

    let startup_path = startup_shortcut();
    let startup_enabled =
        startup_path.as_ref().is_some_and(|path| path.is_file()) && !startup_disabled_by_windows();
    let search_supported = user_shortcut.is_some();
    let startup_supported = startup_path.is_some();

    IntegrationStatus {
        platform: "windows".to_string(),
        executable: path_string(exe),
        search_registered,
        search_entry: search_entry.map(|path| path_string(&path)),
        search_supported,
        search_managed,
        search_note: None,
        startup_enabled,
        startup_entry: startup_path.map(|path| path_string(&path)),
        startup_supported,
    }
}

#[cfg(windows)]
fn set_search_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let user = user_search_shortcut()
        .ok_or_else(|| "APPDATA is not set; cannot locate the Start Menu".to_string())?;
    let common = common_search_shortcut().filter(|path| path.is_file());
    if enabled {
        if common.is_some() {
            return Ok(());
        }
        return create_shortcut(&user, exe, APP_DESCRIPTION);
    }
    match std::fs::remove_file(&user) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            if common.is_some() {
                Err(
                    "VectorForge is registered in the all-users Start Menu; remove it with the Windows installer."
                        .to_string(),
                )
            } else {
                Ok(())
            }
        }
        Err(error) => Err(format!("Cannot remove {}: {error}", user.display())),
    }
}

#[cfg(windows)]
fn set_startup_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let path = startup_shortcut()
        .ok_or_else(|| "APPDATA is not set; cannot locate the Startup folder".to_string())?;
    // Drop an old Task Manager "Disabled" flag so the switch here really works.
    if startup_disabled_by_windows() {
        startup_approval("delete", &["/f"]);
    }
    if enabled {
        return create_shortcut(&path, exe, APP_DESCRIPTION);
    }
    match std::fs::remove_file(&path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("Cannot remove {}: {error}", path.display())),
    }
}

// ---------------------------------------------------------------------------
// macOS: Applications alias + LaunchAgent
// ---------------------------------------------------------------------------

#[cfg(any(target_os = "macos", test))]
fn app_bundle_for_exe(exe: &Path) -> Option<PathBuf> {
    exe.ancestors()
        .find(|path| {
            path.extension()
                .and_then(|extension| extension.to_str())
                .is_some_and(|extension| extension.eq_ignore_ascii_case("app"))
        })
        .map(Path::to_path_buf)
}

#[cfg(any(target_os = "macos", test))]
fn xml_escape(text: &str) -> String {
    let mut escaped = String::with_capacity(text.len());
    for character in text.chars() {
        match character {
            '&' => escaped.push_str("&amp;"),
            '<' => escaped.push_str("&lt;"),
            '>' => escaped.push_str("&gt;"),
            '"' => escaped.push_str("&quot;"),
            '\'' => escaped.push_str("&apos;"),
            other => escaped.push(other),
        }
    }
    escaped
}

#[cfg(any(target_os = "macos", test))]
fn launch_agent_content(exe: &Path) -> String {
    let executable = xml_escape(&path_string(exe));
    format!(
        r#"<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{APP_ID}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{executable}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>ProcessType</key>
  <string>Interactive</string>
</dict>
</plist>
"#
    )
}

#[cfg(target_os = "macos")]
fn home_dir() -> Result<PathBuf, String> {
    non_empty_env("HOME").ok_or_else(|| "HOME is not set".to_string())
}

#[cfg(target_os = "macos")]
fn applications_folder(home: &Path) -> PathBuf {
    home.join("Applications")
}

#[cfg(target_os = "macos")]
fn alias_path(home: &Path) -> PathBuf {
    applications_folder(home).join(format!("{APP_NAME}.app"))
}

#[cfg(target_os = "macos")]
fn launch_agent_path(home: &Path) -> PathBuf {
    home.join("Library")
        .join("LaunchAgents")
        .join(format!("{APP_ID}.plist"))
}

#[cfg(target_os = "macos")]
fn symlink_points_to(link: &Path, target: &Path) -> bool {
    let Ok(destination) = std::fs::read_link(link) else {
        return false;
    };
    if destination == target {
        return true;
    }
    match (std::fs::canonicalize(link), std::fs::canonicalize(target)) {
        (Ok(left), Ok(right)) => left == right,
        _ => false,
    }
}

#[cfg(target_os = "macos")]
fn register_with_launch_services(bundle: &Path) {
    use std::process::{Command, Stdio};

    const LSREGISTER: &str = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister";
    if !Path::new(LSREGISTER).is_file() {
        return;
    }
    let _ = Command::new(LSREGISTER)
        .arg("-f")
        .arg(bundle)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

#[cfg(target_os = "macos")]
fn platform_status(exe: &Path) -> IntegrationStatus {
    let startup_path = home_dir().ok().map(|home| launch_agent_path(&home));
    let startup_enabled = startup_path.as_ref().is_some_and(|path| path.is_file());

    let Ok(home) = home_dir() else {
        return IntegrationStatus {
            platform: "macos".to_string(),
            executable: path_string(exe),
            search_registered: false,
            search_entry: None,
            search_supported: false,
            search_managed: false,
            search_note: Some("HOME is not set; cannot locate ~/Applications.".to_string()),
            startup_enabled: false,
            startup_entry: None,
            startup_supported: false,
        };
    };
    let alias = alias_path(&home);
    let apps_folder = applications_folder(&home);
    let bundle = app_bundle_for_exe(exe);
    let (search_registered, search_entry, search_supported, search_managed, search_note) =
        match bundle {
            None => (
                false,
                Some(alias),
                false,
                false,
                Some("Search registration needs the packaged VectorForge.app bundle.".to_string()),
            ),
            Some(bundle) => {
                let in_applications =
                    bundle.starts_with("/Applications") || bundle.starts_with(&apps_folder);
                if in_applications {
                    (true, Some(bundle), true, true, None)
                } else {
                    let linked = symlink_points_to(&alias, &bundle);
                    (linked, Some(alias), true, false, None)
                }
            }
        };

    IntegrationStatus {
        platform: "macos".to_string(),
        executable: path_string(exe),
        search_registered,
        search_entry: search_entry.map(|path| path_string(&path)),
        search_supported,
        search_managed,
        search_note,
        startup_enabled,
        startup_entry: startup_path.map(|path| path_string(&path)),
        startup_supported: true,
    }
}

#[cfg(target_os = "macos")]
fn set_search_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let home = home_dir()?;
    let bundle = app_bundle_for_exe(exe).ok_or_else(|| {
        "Search registration needs the packaged VectorForge.app bundle.".to_string()
    })?;
    let apps_folder = applications_folder(&home);
    let alias = alias_path(&home);
    let in_applications = bundle.starts_with("/Applications") || bundle.starts_with(&apps_folder);
    if in_applications {
        if enabled {
            register_with_launch_services(&bundle);
            return Ok(());
        }
        return Err(
            "VectorForge runs from an Applications folder; remove or move the app bundle to unregister it."
                .to_string(),
        );
    }

    if enabled {
        std::fs::create_dir_all(&apps_folder)
            .map_err(|error| format!("Cannot create {}: {error}", apps_folder.display()))?;
        match std::fs::symlink_metadata(&alias) {
            Ok(metadata) if metadata.file_type().is_symlink() => {
                std::fs::remove_file(&alias)
                    .map_err(|error| format!("Cannot replace {}: {error}", alias.display()))?;
            }
            Ok(_) => {
                return Err(format!(
                    "{} already exists and is not an alias; move it away first.",
                    alias.display()
                ));
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => return Err(format!("Cannot inspect {}: {error}", alias.display())),
        }
        std::os::unix::fs::symlink(&bundle, &alias)
            .map_err(|error| format!("Cannot create {}: {error}", alias.display()))?;
        register_with_launch_services(&bundle);
        return Ok(());
    }

    match std::fs::symlink_metadata(&alias) {
        Ok(metadata) if metadata.file_type().is_symlink() => {
            if symlink_points_to(&alias, &bundle) {
                std::fs::remove_file(&alias)
                    .map_err(|error| format!("Cannot remove {}: {error}", alias.display()))?;
            }
            Ok(())
        }
        Ok(_) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("Cannot inspect {}: {error}", alias.display())),
    }
}

/// Path of the executable a LaunchAgent written by this app starts.
#[cfg(any(target_os = "macos", test))]
fn launch_agent_target(content: &str) -> Option<PathBuf> {
    let (_, rest) = content.split_once("<array>")?;
    let (_, rest) = rest.split_once("<string>")?;
    let (path, _) = rest.split_once("</string>")?;
    Some(PathBuf::from(
        path.replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&quot;", "\"")
            .replace("&apos;", "'")
            .replace("&amp;", "&"),
    ))
}

/// Point existing entries at this app when their old target is gone.
#[cfg(target_os = "macos")]
fn repair_stale_entries(exe: &Path) -> Result<(), String> {
    let home = home_dir()?;
    let agent = launch_agent_path(&home);
    let stale_agent = std::fs::read_to_string(&agent)
        .ok()
        .and_then(|content| launch_agent_target(&content))
        .is_some_and(|target| !target.exists());
    if stale_agent {
        set_startup_enabled(exe, true)?;
    }
    let alias = alias_path(&home);
    let dangling_alias = std::fs::symlink_metadata(&alias)
        .is_ok_and(|metadata| metadata.file_type().is_symlink())
        && !alias.exists();
    if dangling_alias && app_bundle_for_exe(exe).is_some() {
        set_search_enabled(exe, true)?;
    }
    Ok(())
}

#[cfg(target_os = "macos")]
fn unload_launch_agent() {
    use std::process::{Command, Stdio};

    let uid = unsafe { libc::getuid() };
    let target = format!("gui/{uid}/{APP_ID}");
    let _ = Command::new("/bin/launchctl")
        .args(["bootout", &target])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

#[cfg(target_os = "macos")]
fn set_startup_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let home = home_dir()?;
    let path = launch_agent_path(&home);
    if enabled {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)
                .map_err(|error| format!("Cannot create {}: {error}", parent.display()))?;
        }
        std::fs::write(&path, launch_agent_content(exe))
            .map_err(|error| format!("Cannot write {}: {error}", path.display()))?;
        return Ok(());
    }
    unload_launch_agent();
    match std::fs::remove_file(&path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("Cannot remove {}: {error}", path.display())),
    }
}

// ---------------------------------------------------------------------------
// Linux: XDG application entry + XDG autostart entry
// ---------------------------------------------------------------------------

#[cfg(any(target_os = "linux", test))]
fn desktop_exec_arg(path: &Path) -> String {
    let raw = path.to_string_lossy();
    let mut escaped = String::with_capacity(raw.len() + 2);
    for character in raw.chars() {
        match character {
            '"' | '`' | '$' | '\\' => {
                escaped.push('\\');
                escaped.push(character);
            }
            '%' => escaped.push_str("%%"),
            other => escaped.push(other),
        }
    }
    format!("\"{escaped}\"")
}

#[cfg(any(target_os = "linux", test))]
fn search_entry_content(target: &Path) -> String {
    format!(
        "[Desktop Entry]\nType=Application\nVersion=1.0\nName={APP_NAME}\nComment={APP_DESCRIPTION}\nExec={}\nIcon=vectorforge-desktop\nTerminal=false\nCategories=Graphics;VectorGraphics;\nStartupNotify=true\nStartupWMClass=vectorforge-desktop\n",
        desktop_exec_arg(target)
    )
}

#[cfg(any(target_os = "linux", test))]
fn autostart_content(target: &Path) -> String {
    format!(
        "[Desktop Entry]\nType=Application\nVersion=1.0\nName={APP_NAME}\nComment={APP_DESCRIPTION}\nExec={}\nIcon=vectorforge-desktop\nTerminal=false\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=3\nHidden=false\n",
        desktop_exec_arg(target)
    )
}

/// Path of the executable a desktop entry written by this app starts.
#[cfg(any(target_os = "linux", test))]
fn desktop_entry_target(content: &str) -> Option<PathBuf> {
    let quoted = content
        .lines()
        .find_map(|line| line.strip_prefix("Exec=\""))?
        .strip_suffix('"')?;
    let mut path = String::with_capacity(quoted.len());
    let mut characters = quoted.chars();
    while let Some(character) = characters.next() {
        match character {
            // Both `\x` and `%%` stand for their second character.
            '\\' | '%' => path.push(characters.next()?),
            other => path.push(other),
        }
    }
    Some(PathBuf::from(path))
}

/// Point existing entries at this app when their old target is gone.
#[cfg(target_os = "linux")]
fn repair_stale_entries(exe: &Path) -> Result<(), String> {
    let is_stale = |entry: Option<PathBuf>| {
        entry
            .and_then(|path| std::fs::read_to_string(path).ok())
            .and_then(|content| desktop_entry_target(&content))
            .is_some_and(|target| !target.exists())
    };
    if is_stale(autostart_entry()) {
        set_startup_enabled(exe, true)?;
    }
    if is_stale(user_desktop_entry()) {
        set_search_enabled(exe, true)?;
    }
    Ok(())
}

#[cfg(target_os = "linux")]
const SYSTEM_DESKTOP_ENTRIES: [&str; 4] = [
    "/usr/share/applications/VectorForge.desktop",
    "/usr/local/share/applications/VectorForge.desktop",
    "/usr/share/applications/vectorforge-desktop.desktop",
    "/usr/local/share/applications/vectorforge-desktop.desktop",
];

#[cfg(target_os = "linux")]
fn data_home() -> Option<PathBuf> {
    non_empty_env("XDG_DATA_HOME")
        .or_else(|| non_empty_env("HOME").map(|home| home.join(".local").join("share")))
}

#[cfg(target_os = "linux")]
fn config_home() -> Option<PathBuf> {
    non_empty_env("XDG_CONFIG_HOME")
        .or_else(|| non_empty_env("HOME").map(|home| home.join(".config")))
}

#[cfg(target_os = "linux")]
fn user_desktop_entry() -> Option<PathBuf> {
    data_home().map(|base| {
        base.join("applications")
            .join("vectorforge-desktop.desktop")
    })
}

#[cfg(target_os = "linux")]
fn autostart_entry() -> Option<PathBuf> {
    config_home().map(|base| base.join("autostart").join("vectorforge-desktop.desktop"))
}

#[cfg(target_os = "linux")]
fn system_desktop_entry() -> Option<PathBuf> {
    SYSTEM_DESKTOP_ENTRIES
        .iter()
        .map(PathBuf::from)
        .find(|path| path.is_file())
}

/// An AppImage does not install its icon, so the entry would show a blank one.
#[cfg(target_os = "linux")]
fn install_icon() {
    let Some(folder) = data_home().map(|base| base.join("icons/hicolor/128x128/apps")) else {
        return;
    };
    let icon = include_bytes!("../icons/128x128.png");
    let written = std::fs::create_dir_all(&folder)
        .and_then(|()| std::fs::write(folder.join("vectorforge-desktop.png"), icon));
    if let Err(error) = written {
        eprintln!("VectorForge: could not install the launcher icon: {error}");
    }
}

#[cfg(target_os = "linux")]
fn launch_target(exe: &Path) -> PathBuf {
    non_empty_env("APPIMAGE").unwrap_or_else(|| exe.to_path_buf())
}

#[cfg(target_os = "linux")]
fn refresh_desktop_database(directory: &Path) {
    use std::process::{Command, Stdio};

    let _ = Command::new("update-desktop-database")
        .arg(directory)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

#[cfg(target_os = "linux")]
fn platform_status(exe: &Path) -> IntegrationStatus {
    let user_entry = user_desktop_entry();
    let system_entry = system_desktop_entry();
    let target = launch_target(exe);
    let expected = search_entry_content(&target);

    let (search_registered, search_entry, search_supported, search_managed) =
        if let Some(system) = system_entry {
            (true, Some(system), true, true)
        } else if let Some(user) = user_entry {
            let current = std::fs::read_to_string(&user)
                .map(|content| content == expected)
                .unwrap_or(false);
            (current, Some(user), true, false)
        } else {
            (false, None, false, false)
        };

    let startup_path = autostart_entry();
    let startup_expected = autostart_content(&target);
    let startup_enabled = startup_path.as_ref().is_some_and(|path| {
        std::fs::read_to_string(path)
            .map(|content| content == startup_expected)
            .unwrap_or(false)
    });

    IntegrationStatus {
        platform: "linux".to_string(),
        executable: path_string(exe),
        search_registered,
        search_entry: search_entry.map(|path| path_string(&path)),
        search_supported,
        search_managed,
        search_note: None,
        startup_enabled,
        startup_entry: startup_path.map(|path| path_string(&path)),
        startup_supported: autostart_entry().is_some(),
    }
}

#[cfg(target_os = "linux")]
fn set_search_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let user =
        user_desktop_entry().ok_or_else(|| "XDG_DATA_HOME and HOME are not set".to_string())?;
    if system_desktop_entry().is_some() {
        if enabled {
            return Ok(());
        }
        return Err(
            "VectorForge's launcher entry is provided by the system package; uninstall the package to remove it."
                .to_string(),
        );
    }
    if enabled {
        let Some(parent) = user.parent() else {
            return Err(format!("Invalid desktop entry path: {}", user.display()));
        };
        std::fs::create_dir_all(parent)
            .map_err(|error| format!("Cannot create {}: {error}", parent.display()))?;
        install_icon();
        let target = launch_target(exe);
        std::fs::write(&user, search_entry_content(&target))
            .map_err(|error| format!("Cannot write {}: {error}", user.display()))?;
        refresh_desktop_database(parent);
        return Ok(());
    }
    match std::fs::remove_file(&user) {
        Ok(()) => {
            if let Some(parent) = user.parent() {
                refresh_desktop_database(parent);
            }
            Ok(())
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("Cannot remove {}: {error}", user.display())),
    }
}

#[cfg(target_os = "linux")]
fn set_startup_enabled(exe: &Path, enabled: bool) -> Result<(), String> {
    let path =
        autostart_entry().ok_or_else(|| "XDG_CONFIG_HOME and HOME are not set".to_string())?;
    if enabled {
        let Some(parent) = path.parent() else {
            return Err(format!("Invalid autostart path: {}", path.display()));
        };
        std::fs::create_dir_all(parent)
            .map_err(|error| format!("Cannot create {}: {error}", parent.display()))?;
        install_icon();
        let target = launch_target(exe);
        std::fs::write(&path, autostart_content(&target))
            .map_err(|error| format!("Cannot write {}: {error}", path.display()))?;
        return Ok(());
    }
    match std::fs::remove_file(&path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("Cannot remove {}: {error}", path.display())),
    }
}

// ---------------------------------------------------------------------------
// Other platforms
// ---------------------------------------------------------------------------

#[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
fn platform_status(exe: &Path) -> IntegrationStatus {
    IntegrationStatus {
        platform: std::env::consts::OS.to_string(),
        executable: path_string(exe),
        search_registered: false,
        search_entry: None,
        search_supported: false,
        search_managed: false,
        search_note: Some("System integration is not supported on this platform.".to_string()),
        startup_enabled: false,
        startup_entry: None,
        startup_supported: false,
    }
}

#[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
fn repair_stale_entries(_exe: &Path) -> Result<(), String> {
    Ok(())
}

#[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
fn set_search_enabled(_exe: &Path, _enabled: bool) -> Result<(), String> {
    Err("System search registration is not supported on this platform.".to_string())
}

#[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
fn set_startup_enabled(_exe: &Path, _enabled: bool) -> Result<(), String> {
    Err("Start at login is not supported on this platform.".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn linux_desktop_exec_quotes_and_escapes_paths() {
        assert_eq!(
            desktop_exec_arg(Path::new("/opt/My Apps/VectorForge")),
            "\"/opt/My Apps/VectorForge\""
        );
        assert_eq!(
            desktop_exec_arg(Path::new("/opt/a$b/`c`/d\"e\\f%g")),
            "\"/opt/a\\$b/\\`c\\`/d\\\"e\\\\f%%g\""
        );
    }

    #[test]
    fn linux_desktop_entries_use_the_app_name_and_target() {
        let target = Path::new("/opt/VectorForge/vectorforge-desktop");
        let search = search_entry_content(target);
        assert!(search.starts_with("[Desktop Entry]\n"));
        assert!(search.contains("Name=VectorForge\n"));
        assert!(search.contains("Type=Application\n"));
        assert!(search.contains("Exec=\"/opt/VectorForge/vectorforge-desktop\"\n"));
        assert!(search.contains("Categories=Graphics;VectorGraphics;\n"));
        assert!(search.contains("StartupWMClass=vectorforge-desktop\n"));

        let autostart = autostart_content(target);
        assert!(autostart.contains("X-GNOME-Autostart-enabled=true\n"));
        assert!(autostart.contains("Hidden=false\n"));
        assert!(autostart.contains("Exec=\"/opt/VectorForge/vectorforge-desktop\"\n"));
    }

    #[test]
    fn macos_launch_agent_is_a_valid_plist_with_escaped_path() {
        let content = launch_agent_content(Path::new(
            "/Applications/A&B/VectorForge.app/Contents/MacOS/vectorforge-desktop",
        ));
        assert!(content.starts_with("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"));
        assert!(content.contains("<key>Label</key>\n  <string>dev.vectorforge.desktop</string>"));
        assert!(content.contains("<key>RunAtLoad</key>\n  <true/>"));
        assert!(content.contains(
            "<string>/Applications/A&amp;B/VectorForge.app/Contents/MacOS/vectorforge-desktop</string>"
        ));
    }

    #[test]
    fn written_entries_give_back_their_target() {
        for path in ["/opt/My Apps/Vector&Forge", "/opt/a$b/`c`/d\"e\\f%g"] {
            let path = Path::new(path);
            assert_eq!(
                desktop_entry_target(&autostart_content(path)).as_deref(),
                Some(path)
            );
            assert_eq!(
                desktop_entry_target(&search_entry_content(path)).as_deref(),
                Some(path)
            );
            assert_eq!(
                launch_agent_target(&launch_agent_content(path)).as_deref(),
                Some(path)
            );
        }
        assert_eq!(desktop_entry_target("[Desktop Entry]\nExec=other\n"), None);
    }

    #[test]
    fn task_manager_switch_is_read_from_the_first_byte() {
        let line = |data: &str| format!("    VectorForge.lnk    REG_BINARY    {data}\r\n");
        assert!(startup_value_is_disabled(&line("0300000012AB")));
        assert!(!startup_value_is_disabled(&line("020000000000")));
        assert!(!startup_value_is_disabled(""));
    }

    /// Real shortcuts in a temporary folder, never in the user's Start Menu.
    #[cfg(windows)]
    #[test]
    fn windows_shortcut_is_dead_only_after_its_target_is_gone() {
        let folder = std::env::temp_dir().join(format!("vf-lnk-čť-{}", std::process::id()));
        std::fs::create_dir_all(&folder).expect("folder");
        let target = folder.join("Vector Forge's app.exe");
        std::fs::write(&target, b"x").expect("target");
        let link = folder.join("VectorForge.lnk");
        create_shortcut(&link, &target, APP_DESCRIPTION).expect("shortcut");
        assert!(!shortcut_is_dead(&link));
        std::fs::remove_file(&target).expect("remove target");
        assert!(shortcut_is_dead(&link));
        std::fs::remove_dir_all(&folder).expect("clean up");
    }

    #[test]
    fn app_bundle_is_found_from_the_executable_path() {
        assert_eq!(
            app_bundle_for_exe(Path::new(
                "/Applications/VectorForge.app/Contents/MacOS/vectorforge-desktop"
            )),
            Some(PathBuf::from("/Applications/VectorForge.app"))
        );
        assert_eq!(
            app_bundle_for_exe(Path::new(
                "/Users/test/VectorForge/target/debug/vectorforge-desktop"
            )),
            None
        );
    }

    #[test]
    fn integration_status_serializes_camel_case_fields() {
        let status = IntegrationStatus {
            platform: "linux".to_string(),
            executable: "/opt/vectorforge".to_string(),
            search_registered: true,
            search_entry: Some(
                "/home/u/.local/share/applications/vectorforge-desktop.desktop".into(),
            ),
            search_supported: true,
            search_managed: false,
            search_note: None,
            startup_enabled: true,
            startup_entry: Some("/home/u/.config/autostart/vectorforge-desktop.desktop".into()),
            startup_supported: true,
        };
        let json = serde_json::to_value(&status).expect("serialize");
        assert_eq!(json["searchRegistered"], true);
        assert_eq!(json["searchSupported"], true);
        assert_eq!(json["searchManaged"], false);
        assert_eq!(json["startupEnabled"], true);
        assert!(json.get("searchRegistered").is_some());
        assert!(json.get("search_registered").is_none());
    }
}
