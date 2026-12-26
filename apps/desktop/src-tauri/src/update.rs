//! Updates from GitHub releases.
//!
//! Security: HTTPS only (redirects too), one fixed repository, and on Windows
//! the installer must match its line in `SHA256SUMS` of the same release before
//! it is started. The checksum protects against damaged or swapped downloads.
//! It is stored next to the installer, so it does not protect against a
//! compromised GitHub account; the installers are not code-signed.
//!
//! Offline mode (Settings -> Privacy) is read from the same settings file the
//! Python sidecar uses and refuses every connection made here.

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use serde::Serialize;
use serde_json::Value;
use sha2::{Digest, Sha256};

const REPOSITORY: &str = "DracieVajko/VectorForge";
const CHECKSUMS: &str = "SHA256SUMS";
const MAX_BYTES: u64 = 400 * 1024 * 1024;

pub fn releases_page() -> String {
    format!("https://github.com/{REPOSITORY}/releases")
}

/// Failure with a stable code; the window shows its own translated text.
#[derive(Debug, Serialize)]
pub struct UpdateError {
    pub code: &'static str,
    pub detail: String,
}

fn failure(code: &'static str, detail: impl ToString) -> UpdateError {
    UpdateError {
        code,
        detail: detail.to_string(),
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Update {
    pub current: String,
    pub latest: String,
    pub newer: bool,
    /// This copy can download and start the installer itself.
    pub installable: bool,
}

#[derive(Debug, PartialEq, Eq)]
struct Release {
    version: String,
    installer_url: Option<String>,
    checksum_url: Option<String>,
}

fn installer_name(version: &str) -> String {
    format!("VectorForge_{version}_x64-setup.exe")
}

/// `1.2.3` as numbers. Anything else, such as a pre-release, is not offered.
fn numbers(version: &str) -> Option<[u64; 3]> {
    let mut parts = version.split('.').map(|part| part.parse().ok());
    let result = [parts.next()??, parts.next()??, parts.next()??];
    parts.next().is_none().then_some(result)
}

fn is_newer(candidate: &str, current: &str) -> bool {
    matches!((numbers(candidate), numbers(current)), (Some(a), Some(b)) if a > b)
}

/// Read GitHub's "latest release" answer.
fn parse_release(value: &Value) -> Result<Release, UpdateError> {
    let text = |key: &str| value.get(key).and_then(Value::as_str).unwrap_or("");
    let tag = text("tag_name");
    if tag.is_empty() {
        return Err(match text("message") {
            "Not Found" => failure("no_release", "no release has been published yet"),
            message => failure("network", format!("GitHub: {message}")),
        });
    }
    let version = tag.trim_start_matches('v').to_string();
    if numbers(&version).is_none() {
        return Err(failure("network", format!("unexpected version {tag:?}")));
    }
    let prefix = format!("https://github.com/{REPOSITORY}/releases/download/{tag}/");
    let find = |name: &str| {
        value
            .get("assets")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter(|item| item.get("name").and_then(Value::as_str) == Some(name))
            .filter_map(|item| item.get("browser_download_url").and_then(Value::as_str))
            .find(|url| url.starts_with(&prefix))
            .map(str::to_string)
    };
    Ok(Release {
        installer_url: find(&installer_name(&version)),
        checksum_url: find(CHECKSUMS),
        version,
    })
}

/// Offline mode; a settings file that cannot be read counts as switched on.
fn offline(data_dir: &Path) -> bool {
    match std::fs::read(data_dir.join("settings.json")) {
        Ok(bytes) => match serde_json::from_slice::<Value>(&bytes) {
            Ok(settings) => settings
                .pointer("/engine/offline")
                .is_some_and(|value| value.as_bool().unwrap_or(true)),
            Err(_) => true,
        },
        Err(error) => error.kind() != std::io::ErrorKind::NotFound,
    }
}

/// curl ships with Windows 10+, macOS and most Linux desktops.
fn curl(url: &str, output: Option<&Path>) -> Result<Vec<u8>, UpdateError> {
    #[cfg(windows)]
    let mut command = {
        use std::os::windows::process::CommandExt;
        // Absolute path: a curl.exe planted next to the app must not run.
        let root = std::env::var_os("SystemRoot").unwrap_or_else(|| "C:\\Windows".into());
        let mut command = Command::new(PathBuf::from(root).join("System32").join("curl.exe"));
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        command
    };
    #[cfg(not(windows))]
    let mut command = Command::new("curl");
    crate::sidecar::without_bundled_libraries(&mut command);

    command.stdin(Stdio::null());
    // -q first: ignore a personal curl configuration.
    command.args(["-q", "-sSL", "--proto", "=https", "--proto-redir", "=https"]);
    command.args(["--connect-timeout", "15", "--retry", "2"]);
    command.args(["--max-filesize", &MAX_BYTES.to_string()]);
    command.args(["-A", "VectorForge"]);
    match output {
        Some(path) => {
            command.args(["-f", "--max-time", "900", "-o"]).arg(path);
        }
        None => {
            command.args(["--max-time", "30"]);
        }
    }
    let result = command
        .arg("--")
        .arg(url)
        .output()
        .map_err(|error| failure("curl_missing", error))?;
    if !result.status.success() {
        let reason = String::from_utf8_lossy(&result.stderr);
        return Err(failure("network", reason.trim()));
    }
    Ok(result.stdout)
}

fn latest(data_dir: &Path) -> Result<Release, UpdateError> {
    if offline(data_dir) {
        return Err(failure("offline_mode", "offline mode is on"));
    }
    let url = format!("https://api.github.com/repos/{REPOSITORY}/releases/latest");
    let value: Value =
        serde_json::from_slice(&curl(&url, None)?).map_err(|error| failure("network", error))?;
    parse_release(&value)
}

/// Only copies made by the Windows setup program are updated in place; MSI,
/// macOS and Linux copies are updated from the download page.
fn installed_by_setup() -> bool {
    cfg!(windows)
        && std::env::current_exe()
            .ok()
            .and_then(|exe| Some(exe.parent()?.join("uninstall.exe")))
            .is_some_and(|path| path.is_file())
}

pub fn check(data_dir: &Path, current: &str) -> Result<Update, UpdateError> {
    let release = latest(data_dir)?;
    Ok(Update {
        current: current.to_string(),
        newer: is_newer(&release.version, current),
        installable: installed_by_setup()
            && release.installer_url.is_some()
            && release.checksum_url.is_some(),
        latest: release.version,
    })
}

/// Compare `file` with its line in the text of a `sha256sum` file.
fn verify(file: &Path, name: &str, sums: &str) -> Result<(), UpdateError> {
    let expected = sums
        .lines()
        .filter_map(|line| line.split_once(char::is_whitespace))
        .find(|(_, listed)| listed.trim_start().trim_start_matches('*') == name)
        .map(|(sum, _)| sum.to_ascii_lowercase())
        .ok_or_else(|| failure("checksum", format!("{name} is not in {CHECKSUMS}")))?;
    let mut hasher = Sha256::new();
    let mut input = std::fs::File::open(file).map_err(|error| failure("disk", error))?;
    std::io::copy(&mut input, &mut hasher).map_err(|error| failure("disk", error))?;
    let actual: String = hasher
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    if actual == expected {
        Ok(())
    } else {
        Err(failure(
            "checksum",
            format!("expected {expected}, got {actual}"),
        ))
    }
}

/// Download and verify the installer; returns its path, ready to be started.
pub fn download(data_dir: &Path, current: &str) -> Result<PathBuf, UpdateError> {
    if !installed_by_setup() {
        return Err(failure(
            "unsupported",
            "this copy is updated from the download page",
        ));
    }
    let release = latest(data_dir)?;
    if !is_newer(&release.version, current) {
        return Err(failure("no_release", "this is already the newest version"));
    }
    let (Some(installer_url), Some(checksum_url)) = (release.installer_url, release.checksum_url)
    else {
        return Err(failure(
            "unsupported",
            "the release has no installer for this system",
        ));
    };
    let folder = data_dir.join("updates");
    let _ = std::fs::remove_dir_all(&folder); // earlier downloads
    std::fs::create_dir_all(&folder).map_err(|error| failure("disk", error))?;
    let name = installer_name(&release.version);
    let file = folder.join(&name);
    let sums = String::from_utf8_lossy(&curl(&checksum_url, None)?).into_owned();
    curl(&installer_url, Some(&file))?;
    if let Err(error) = verify(&file, &name, &sums) {
        let _ = std::fs::remove_file(&file);
        return Err(error);
    }
    Ok(file)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn temp(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("vf-update-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn versions_compare_by_number() {
        assert!(is_newer("0.10.0", "0.9.9"));
        assert!(!is_newer("0.2.0", "0.2.0"));
        assert!(!is_newer("0.1.9", "0.2.0"));
        assert!(!is_newer("1.0.0-beta", "0.2.0"));
        assert!(!is_newer("nonsense", "0.2.0"));
    }

    #[test]
    fn release_keeps_only_links_of_this_repository() {
        let good = format!(
            "https://github.com/{REPOSITORY}/releases/download/v1.2.3/VectorForge_1.2.3_x64-setup.exe"
        );
        let release = parse_release(&json!({"tag_name": "v1.2.3", "assets": [
            {"name": "VectorForge_1.2.3_x64-setup.exe", "browser_download_url": good},
            {"name": "SHA256SUMS", "browser_download_url": "https://evil.example/SHA256SUMS"}
        ]}))
        .unwrap();
        assert_eq!(release.version, "1.2.3");
        assert_eq!(release.installer_url, Some(good));
        assert_eq!(release.checksum_url, None);
    }

    #[test]
    fn missing_release_and_strange_tags_are_errors() {
        let missing = parse_release(&json!({"message": "Not Found"})).unwrap_err();
        assert_eq!(missing.code, "no_release");
        assert!(parse_release(&json!({"tag_name": "v1.0/../../x"})).is_err());
    }

    #[test]
    fn checksum_must_match_the_line_of_this_file() {
        let dir = temp("sum");
        let file = dir.join("a.exe");
        std::fs::write(&file, b"abc").unwrap();
        let sum = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
        assert!(verify(&file, "a.exe", &format!("{sum}  a.exe\n")).is_ok());
        assert!(verify(&file, "a.exe", &format!("{sum} *a.exe\n")).is_ok());
        assert!(verify(&file, "a.exe", &format!("{sum}  b.exe\n")).is_err());
        assert!(verify(
            &file,
            "a.exe",
            &format!("{}  a.exe\n", sum.replace('b', "c"))
        )
        .is_err());
        assert!(verify(&file, "a.exe", "").is_err());
        std::fs::remove_dir_all(dir).ok();
    }

    #[test]
    fn offline_mode_is_read_from_the_settings_file() {
        let dir = temp("offline");
        let settings = dir.join("settings.json");
        assert!(!offline(&dir));
        for (text, expected) in [
            (r#"{"engine":{"offline":true}}"#, true),
            (r#"{"engine":{"offline":false}}"#, false),
            (r#"{"engine":{}}"#, false),
            ("{broken", true),
        ] {
            std::fs::write(&settings, text).unwrap();
            assert_eq!(offline(&dir), expected, "{text}");
        }
        std::fs::write(&settings, r#"{"engine":{"offline":true}}"#).unwrap();
        assert_eq!(check(&dir, "0.2.0").unwrap_err().code, "offline_mode");
        std::fs::remove_dir_all(dir).ok();
    }
}
