//! Updates from GitHub releases.
//!
//! How a copy is updated depends on how it was installed: the Windows setup and
//! the Linux packages are installed by their own tools, an AppImage and the
//! macOS app are replaced. Linux packages belong to the system, so its own
//! dialog asks for the password.
//!
//! Security: HTTPS only (redirects too), one fixed repository, and the file
//! must match its line in `SHA256SUMS` of the same release before it is used. The checksum protects against damaged or swapped downloads.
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

/// How this copy was installed.
#[derive(Clone, Debug, PartialEq, Eq)]
#[allow(dead_code)] // every system makes only its own kinds
enum Install {
    /// Windows setup.
    Setup,
    /// The AppImage file itself.
    AppImage(PathBuf),
    Deb,
    Rpm,
    /// The `.app` folder on macOS.
    MacApp(PathBuf),
}

/// Name of the release file for this kind of installation.
fn file_name(install: &Install, version: &str) -> String {
    match install {
        Install::Setup => format!("VectorForge_{version}_x64-setup.exe"),
        Install::AppImage(_) => format!("VectorForge_{version}_amd64.AppImage"),
        Install::Deb => format!("VectorForge_{version}_amd64.deb"),
        Install::Rpm => format!("VectorForge-{version}-1.x86_64.rpm"),
        Install::MacApp(_) => {
            let arch = if cfg!(target_arch = "aarch64") {
                "aarch64"
            } else {
                "x64"
            };
            format!("VectorForge_{version}_{arch}.dmg")
        }
    }
}

/// `None` for a copy built from source or put somewhere this program may not
/// write; the download page is offered then.
fn this_install() -> Option<Install> {
    let exe = std::env::current_exe().ok()?;
    #[cfg(windows)]
    {
        let setup = exe.parent()?.join("uninstall.exe").is_file();
        setup.then_some(Install::Setup)
    }
    #[cfg(target_os = "macos")]
    {
        let app = bundle_of(&exe)?;
        writable(app.parent()?).then_some(Install::MacApp(app))
    }
    #[cfg(target_os = "linux")]
    {
        if let Some(image) = std::env::var_os("APPIMAGE").map(PathBuf::from) {
            return (image.is_file() && writable(image.parent()?))
                .then_some(Install::AppImage(image));
        }
        if !on_path("pkexec") {
            return None;
        }
        let owned_by = |program: &str, option: &str| {
            Command::new(program)
                .arg(option)
                .arg(&exe)
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .is_ok_and(|status| status.success())
        };
        if owned_by("dpkg-query", "-S") {
            Some(Install::Deb)
        } else if owned_by("rpm", "-qf") {
            Some(Install::Rpm)
        } else {
            None
        }
    }
}

/// The app around the running program. macOS runs an app that was never moved
/// out of the download from a read-only copy; that one cannot be replaced.
#[cfg(any(target_os = "macos", test))]
fn bundle_of(exe: &Path) -> Option<PathBuf> {
    let app = exe.ancestors().nth(3)?;
    let moved = !app
        .components()
        .any(|part| part.as_os_str() == "AppTranslocation");
    (moved && app.extension().is_some_and(|end| end == "app")).then(|| app.to_path_buf())
}

#[cfg(unix)]
fn writable(folder: &Path) -> bool {
    let probe = folder.join(format!(".vectorforge-write-test-{}", std::process::id()));
    let ok = std::fs::write(&probe, b"").is_ok();
    let _ = std::fs::remove_file(probe);
    ok
}

#[cfg(target_os = "linux")]
fn on_path(program: &str) -> bool {
    std::env::var_os("PATH")
        .is_some_and(|path| std::env::split_paths(&path).any(|dir| dir.join(program).is_file()))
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
fn parse_release(value: &Value, install: Option<&Install>) -> Result<Release, UpdateError> {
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
        installer_url: install.and_then(|install| find(&file_name(install, &version))),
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
            // A slow line may take long; only a stalled download is given up.
            command.args(["-f", "--speed-limit", "1000", "--speed-time", "60"]);
            command.args(["--max-time", "7200", "-o"]).arg(path);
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

fn latest(data_dir: &Path, install: Option<&Install>) -> Result<Release, UpdateError> {
    if offline(data_dir) {
        return Err(failure("offline_mode", "offline mode is on"));
    }
    let url = format!("https://api.github.com/repos/{REPOSITORY}/releases/latest");
    let value: Value =
        serde_json::from_slice(&curl(&url, None)?).map_err(|error| failure("network", error))?;
    #[cfg(test)]
    let value = match value["message"].as_str() {
        Some(text) if text.contains("rate limit") => prepared_release().unwrap_or(value),
        _ => value,
    };
    parse_release(&value, install)
}

/// Tests on GitHub's shared machines: the release description fetched by the
/// workflow, for the times when anonymous questions are over the limit.
#[cfg(test)]
fn prepared_release() -> Option<Value> {
    let path = std::env::var_os("UPDATE_TEST_RELEASE")?;
    println!("GitHub's limit is used up; the prepared release description is used");
    serde_json::from_slice(&std::fs::read(path).ok()?).ok()
}

pub fn check(data_dir: &Path, current: &str) -> Result<Update, UpdateError> {
    let install = this_install();
    let release = latest(data_dir, install.as_ref())?;
    Ok(Update {
        current: current.to_string(),
        newer: is_newer(&release.version, current),
        installable: install.is_some()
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

/// What the app has to do when the update is in place.
#[derive(Debug, PartialEq, Eq)]
pub enum Next {
    /// The started setup needs the program closed and opens it again.
    Close,
    Restart,
}

/// Download, verify and install the newest version.
pub fn install(data_dir: &Path, current: &str) -> Result<Next, UpdateError> {
    let install = this_install()
        .ok_or_else(|| failure("unsupported", "this copy is updated from the download page"))?;
    install_as(&install, data_dir, current)
}

fn install_as(install: &Install, data_dir: &Path, current: &str) -> Result<Next, UpdateError> {
    let file = download(data_dir, current, install)?;
    let result = match install {
        Install::Setup => {
            Command::new(&file)
                .spawn()
                .map_err(|error| failure("disk", error))?;
            return Ok(Next::Close);
        }
        Install::AppImage(image) => replace_file(&file, image),
        Install::Deb => system_install(&["apt-get", "install", "-y", "--"], &file),
        Install::Rpm => system_install(&["rpm", "-U", "--"], &file),
        Install::MacApp(app) => install_dmg(&file, app),
    };
    let _ = std::fs::remove_file(&file);
    result.map(|()| Next::Restart)
}

fn sibling(path: &Path, end: &str) -> PathBuf {
    let mut name = path.file_name().unwrap_or_default().to_os_string();
    name.push(end);
    path.with_file_name(name)
}

/// Put a new program file in place of the running one.
fn replace_file(fresh: &Path, target: &Path) -> Result<(), UpdateError> {
    let staged = sibling(target, ".new");
    let result = std::fs::copy(fresh, &staged).and_then(|_| {
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&staged, std::fs::Permissions::from_mode(0o755))?;
        }
        std::fs::rename(&staged, target)
    });
    result.map_err(|error| {
        let _ = std::fs::remove_file(&staged);
        failure("disk", error)
    })
}

/// Let the system's package tool install the file. `pkexec` shows the
/// system's own password dialog; this program never sees the password.
fn system_install(tool: &[&str], file: &Path) -> Result<(), UpdateError> {
    let mut command = Command::new("pkexec");
    crate::sidecar::without_bundled_libraries(&mut command);
    let result = command
        .args(tool)
        .arg(file)
        .stdin(Stdio::null())
        .output()
        .map_err(|error| failure("system_install", error))?;
    if result.status.success() {
        return Ok(());
    }
    let text = String::from_utf8_lossy(&result.stderr);
    let last = text.trim().lines().last().unwrap_or("").to_string();
    Err(failure("system_install", last))
}

/// Copy the app out of the disk image and swap it with the running one. A
/// running app may be renamed; [`clean_up`] removes it at the next start.
fn install_dmg(image: &Path, app: &Path) -> Result<(), UpdateError> {
    let mount = image.with_extension("mount");
    std::fs::create_dir_all(&mount).map_err(|error| failure("disk", error))?;
    let run = |program: &str, args: &[&std::ffi::OsStr]| {
        let result = Command::new(program)
            .args(args)
            .stdin(Stdio::null())
            .output()
            .map_err(|error| failure("disk", error))?;
        if result.status.success() {
            Ok(())
        } else {
            let reason = String::from_utf8_lossy(&result.stderr);
            Err(failure("disk", reason.trim()))
        }
    };
    let text = std::ffi::OsStr::new;
    run(
        "/usr/bin/hdiutil",
        &[
            text("attach"),
            text("-nobrowse"),
            text("-readonly"),
            text("-mountpoint"),
            mount.as_os_str(),
            image.as_os_str(),
        ],
    )?;
    let staged = sibling(app, ".new");
    let _ = std::fs::remove_dir_all(&staged);
    let copied = run(
        "/usr/bin/ditto",
        &[
            mount.join("VectorForge.app").as_os_str(),
            staged.as_os_str(),
        ],
    );
    let _ = run(
        "/usr/bin/hdiutil",
        &[text("detach"), text("-force"), mount.as_os_str()],
    );
    copied
        .and_then(|()| swap_folder(&staged, app))
        .inspect_err(|_| {
            let _ = std::fs::remove_dir_all(&staged);
        })
}

/// `app` becomes `app.old` and `staged` takes its place, or nothing changes.
fn swap_folder(staged: &Path, app: &Path) -> Result<(), UpdateError> {
    let old = sibling(app, ".old");
    let _ = std::fs::remove_dir_all(&old);
    std::fs::rename(app, &old).map_err(|error| failure("disk", error))?;
    std::fs::rename(staged, app).map_err(|error| {
        let _ = std::fs::rename(&old, app);
        failure("disk", error)
    })
}

/// Remove the version replaced by the last update. Call once at start.
pub fn clean_up() {
    if let Some(Install::MacApp(app)) = this_install() {
        let _ = std::fs::remove_dir_all(sibling(&app, ".old"));
    }
}

/// Download and verify the file for this installation; returns its path.
fn download(data_dir: &Path, current: &str, install: &Install) -> Result<PathBuf, UpdateError> {
    let release = latest(data_dir, Some(install))?;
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
    let name = file_name(install, &release.version);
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
    fn every_installation_has_its_release_file() {
        let name = |install| file_name(&install, "0.2.1");
        assert_eq!(name(Install::Setup), "VectorForge_0.2.1_x64-setup.exe");
        assert_eq!(
            name(Install::AppImage(PathBuf::new())),
            "VectorForge_0.2.1_amd64.AppImage"
        );
        assert_eq!(name(Install::Deb), "VectorForge_0.2.1_amd64.deb");
        assert_eq!(name(Install::Rpm), "VectorForge-0.2.1-1.x86_64.rpm");
        assert!(name(Install::MacApp(PathBuf::new())).ends_with(".dmg"));
    }

    #[test]
    fn a_mac_app_is_found_unless_it_runs_from_a_read_only_copy() {
        let app = Path::new("/Applications/VectorForge.app");
        let exe = app.join("Contents/MacOS/vectorforge");
        assert_eq!(bundle_of(&exe).as_deref(), Some(app));
        let moved = Path::new("/private/var/AppTranslocation/X/d/VectorForge.app/Contents/MacOS/v");
        assert_eq!(bundle_of(moved), None);
        assert_eq!(bundle_of(Path::new("/usr/local/bin/vectorforge")), None);
    }

    #[test]
    fn programs_are_replaced_whole_or_not_at_all() {
        let dir = temp("swap");
        let (fresh, image) = (dir.join("fresh"), dir.join("VectorForge.AppImage"));
        std::fs::write(&fresh, "new").unwrap();
        std::fs::write(&image, "old").unwrap();
        replace_file(&fresh, &image).unwrap();
        assert_eq!(std::fs::read(&image).unwrap(), b"new");
        assert!(replace_file(&dir.join("missing"), &image).is_err());
        assert_eq!(std::fs::read(&image).unwrap(), b"new");

        let (staged, app) = (dir.join("v.app.new"), dir.join("v.app"));
        std::fs::create_dir(&app).unwrap();
        std::fs::write(app.join("old"), "").unwrap();
        assert!(swap_folder(&staged, &app).is_err());
        assert!(app.join("old").is_file());
        std::fs::create_dir(&staged).unwrap();
        swap_folder(&staged, &app).unwrap();
        assert!(!app.join("old").exists() && dir.join("v.app.old/old").is_file());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A real disk image, made and opened by the system's own tools.
    #[cfg(target_os = "macos")]
    #[test]
    fn an_app_is_installed_from_a_disk_image() {
        let dir = temp("dmg");
        let source = dir.join("source");
        std::fs::create_dir_all(source.join("VectorForge.app/Contents")).unwrap();
        std::fs::write(source.join("VectorForge.app/Contents/new"), "").unwrap();
        let image = dir.join("update.dmg");
        let made = Command::new("/usr/bin/hdiutil")
            .args(["create", "-quiet", "-srcfolder"])
            .arg(&source)
            .arg(&image)
            .status()
            .unwrap();
        assert!(made.success());
        let app = dir.join("VectorForge.app");
        std::fs::create_dir(&app).unwrap();
        install_dmg(&image, &app).unwrap();
        assert!(app.join("Contents/new").is_file());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Installs the newest published release over an old copy.
    #[test]
    #[ignore = "downloads the newest release from GitHub"]
    fn real_update_replaces_an_old_version() {
        let dir = temp("real");
        #[cfg(windows)]
        {
            // Starting the setup would install the program on this computer.
            let file = download(&dir, "0.0.1", &Install::Setup).unwrap();
            assert!(std::fs::read(file).unwrap().starts_with(b"MZ"));
        }
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::PermissionsExt;
            let image = dir.join("VectorForge.AppImage");
            std::fs::write(&image, "old").unwrap();
            let install = Install::AppImage(image.clone());
            assert_eq!(install_as(&install, &dir, "0.0.1").unwrap(), Next::Restart);
            assert!(std::fs::read(&image).unwrap().starts_with(b"\x7fELF"));
            let mode = std::fs::metadata(&image).unwrap().permissions().mode();
            assert_eq!(mode & 0o111, 0o111);
            // Root is not asked for a password by pkexec; CI runs it as root.
            if std::env::var_os("VF_TEST_DEB").is_some() {
                assert_eq!(
                    install_as(&Install::Deb, &dir, "0.0.1").unwrap(),
                    Next::Restart
                );
            }
        }
        #[cfg(target_os = "macos")]
        {
            let app = dir.join("VectorForge.app");
            std::fs::create_dir(&app).unwrap();
            let install = Install::MacApp(app.clone());
            assert_eq!(install_as(&install, &dir, "0.0.1").unwrap(), Next::Restart);
            assert!(app.join("Contents/Info.plist").is_file());
            assert!(app.join("Contents/MacOS/vectorforge-sidecar").is_file());
        }
        std::fs::remove_dir_all(&dir).unwrap();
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
        let release = parse_release(
            &json!({"tag_name": "v1.2.3", "assets": [
                {"name": "VectorForge_1.2.3_x64-setup.exe", "browser_download_url": good},
                {"name": "SHA256SUMS", "browser_download_url": "https://evil.example/SHA256SUMS"}
            ]}),
            Some(&Install::Setup),
        )
        .unwrap();
        assert_eq!(release.version, "1.2.3");
        assert_eq!(release.installer_url, Some(good));
        assert_eq!(release.checksum_url, None);
    }

    #[test]
    fn missing_release_and_strange_tags_are_errors() {
        let missing = parse_release(&json!({"message": "Not Found"}), None).unwrap_err();
        assert_eq!(missing.code, "no_release");
        assert!(parse_release(&json!({"tag_name": "v1.0/../../x"}), None).is_err());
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
