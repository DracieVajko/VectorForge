//! Python sidecar supervision.
//!
//! Packaged builds start the bundled `vectorforge-sidecar` executable that sits
//! next to the desktop binary, together with the native `vectorforge` geometry
//! CLI. Development builds spawn `python -m uvicorn` from the checkout instead.
//! Either way the sidecar gets a free loopback port and a per-session token,
//! and is killed when the desktop app exits.
//!
//! NOTE: this file cannot be compiled on machines without MSVC build tools
//! (see docs/superpowers/plans); CI verifies it on GitHub runners.

use std::fs::OpenOptions;
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[cfg(unix)]
use std::os::unix::process::CommandExt;
#[cfg(windows)]
use std::os::windows::process::CommandExt;

/// Hide the console window of the console-mode sidecar on Windows.
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// How long the sidecar may take to open its port. A PyInstaller onefile
/// executable unpacks itself on start, so the packaged sidecar needs more
/// room than the development uvicorn process.
const STARTUP_TIMEOUT: Duration = Duration::from_secs(45);

/// Owns the sidecar process. Managed as Tauri state.
pub struct SidecarHandle {
    child: Mutex<Option<Child>>,
    pub port: u16,
    pub token: String,
}

impl SidecarHandle {
    /// Terminate the whole sidecar process tree and reap it.
    pub fn shutdown(&self) {
        let mut guard = self
            .child
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        if let Some(mut child) = guard.take() {
            terminate_tree(&mut child);
        }
    }
}

/// Kill the sidecar and its children.
///
/// A PyInstaller onefile executable is a bootloader that unpacks itself and
/// forks the real worker. Killing only the bootloader (the `Child` we hold)
/// would leave the worker running, so the whole tree is terminated.
fn terminate_tree(child: &mut Child) {
    let pid = child.id();

    #[cfg(windows)]
    {
        let _ = Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/T", "/F"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
        let _ = child.wait();
    }

    #[cfg(unix)]
    {
        // The sidecar leads its own process group (see configure_child), and
        // the worker inherits it, so signalling the group reaches both.
        let group = pid as i32;
        unsafe {
            libc::kill(-group, libc::SIGTERM);
        }
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if matches!(child.try_wait(), Ok(Some(_))) {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        unsafe {
            libc::kill(-group, libc::SIGKILL);
        }
        let _ = child.wait();
    }
}

/// Platform settings for the spawned sidecar process.
fn configure_child(command: &mut Command) {
    #[cfg(unix)]
    {
        // Own process group so shutdown can signal the whole PyInstaller tree.
        command.process_group(0);
    }
    #[cfg(windows)]
    {
        command.creation_flags(CREATE_NO_WINDOW);
    }
}

fn free_port() -> io::Result<u16> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    Ok(listener.local_addr()?.port())
}

/// Session token for the local API: 32 bytes from the OS CSPRNG, hex encoded.
///
/// Returns `None` when the operating system cannot provide randomness; the
/// caller then treats the sidecar as failed to start instead of falling back
/// to a predictable token.
fn session_token() -> Option<String> {
    use std::fmt::Write as _;

    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).ok()?;
    let mut token = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        let _ = write!(token, "{byte:02x}");
    }
    Some(token)
}

fn health_response_is_ok(response: &[u8]) -> bool {
    let text = String::from_utf8_lossy(response);
    text.starts_with("HTTP/1.1 200") && text.contains("\"status\":\"ok\"")
}

/// Read one `/health` answer to the end.
///
/// The server may send headers and body separately, so a single `read` can
/// return the headers alone. The request asks for `Connection: close`, which
/// makes end-of-stream the end of the answer; size and time stay bounded.
fn read_health_response(stream: &mut impl Read, deadline: Instant) -> Vec<u8> {
    const MAX_RESPONSE: usize = 16 * 1024;
    let mut response = Vec::new();
    let mut chunk = [0u8; 1024];
    while response.len() < MAX_RESPONSE && Instant::now() < deadline {
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(count) => response.extend_from_slice(&chunk[..count]),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(_) => break,
        }
    }
    response
}

/// Wait for a real `/health` answer, not just an open TCP port.
fn wait_for_health(port: u16, timeout: Duration) -> bool {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(200)) {
            let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
            let request = b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
            if stream.write_all(request).is_ok() {
                if health_response_is_ok(&read_health_response(&mut stream, deadline)) {
                    return true;
                }
            }
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    false
}

/// Sidecar diagnostics go to one append-only file under the app data directory.
fn sidecar_log() -> Option<std::fs::File> {
    let base = std::env::var_os("VECTORFORGE_USER_DATA_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    let logs = base.join("logs");
    std::fs::create_dir_all(&logs).ok()?;
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(logs.join("sidecar.log"))
        .ok()
}

/// Locate the bundled sidecar and geometry CLI beside the desktop binary.
///
/// Tauri copies `externalBin` executables next to the main binary
/// (`Contents/MacOS` on macOS, the install directory elsewhere), so no
/// resource-directory lookup is needed. Returns `None` when the executables are
/// absent, which is the normal case for `cargo run` and `tauri dev` without
/// staged binaries.
fn bundled_binaries(exe_dir: &Path) -> Option<(PathBuf, PathBuf)> {
    let suffix = std::env::consts::EXE_SUFFIX;
    let sidecar = exe_dir.join(format!("vectorforge-sidecar{suffix}"));
    if !sidecar.is_file() {
        return None;
    }
    Some((sidecar, exe_dir.join(format!("vectorforge{suffix}"))))
}

fn sidecar_command(port_arg: &str) -> Option<Command> {
    let executable = std::env::current_exe().ok()?;
    let exe_dir = executable.parent()?;
    if let Some((sidecar, cli)) = bundled_binaries(exe_dir) {
        let mut command = Command::new(sidecar);
        command.env("VECTORFORGE_CLI", cli);
        return Some(command);
    }

    // Development fallback: a Python checkout of the backend.
    let backend_dir = std::env::var("VECTORFORGE_BACKEND_DIR").unwrap_or_else(|_| "backend".into());
    let python = std::env::var("VECTORFORGE_PYTHON").unwrap_or_else(|_| "python".into());
    let mut command = Command::new(python);
    command
        .args([
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            port_arg,
        ])
        .current_dir(backend_dir);
    Some(command)
}

/// Start the sidecar. Returns `None` when neither the bundled executable nor a
/// Python backend is available; the UI then runs in offline mode instead of
/// crashing.
pub fn start_sidecar(data_dir: Option<&Path>) -> Option<SidecarHandle> {
    if let Some(directory) = data_dir {
        let _ = std::fs::create_dir_all(directory);
        // The Python sidecar resolves all of its paths from this same root.
        std::env::set_var("VECTORFORGE_USER_DATA_DIR", directory);
    }
    let port = free_port().ok()?;
    let token = session_token()?;
    let port_arg = port.to_string();

    let mut command = sidecar_command(&port_arg)?;
    command
        .env("VECTORFORGE_HOST", "127.0.0.1")
        .env("VECTORFORGE_PORT", &port_arg)
        .env("VECTORFORGE_SESSION_TOKEN", &token);
    match sidecar_log() {
        Some(file) => {
            command.stdout(Stdio::from(file));
            if let Some(error_file) = sidecar_log() {
                command.stderr(Stdio::from(error_file));
            }
        }
        None => {
            command.stdout(Stdio::null()).stderr(Stdio::null());
        }
    }
    configure_child(&mut command);
    let child = command.spawn().ok()?;

    let handle = SidecarHandle {
        child: Mutex::new(Some(child)),
        port,
        token,
    };
    if wait_for_health(port, STARTUP_TIMEOUT) {
        Some(handle)
    } else {
        handle.shutdown();
        None
    }
}

#[cfg(test)]
mod tests {
    use super::{health_response_is_ok, session_token, wait_for_health};
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::time::Duration;

    #[test]
    fn health_probe_accepts_headers_and_body_sent_separately() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).expect("bind");
        let port = listener.local_addr().expect("address").port();
        let server = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("accept");
            let mut request = [0u8; 256];
            let _ = stream.read(&mut request);
            stream
                .write_all(b"HTTP/1.1 200 OK\r\nconnection: close\r\n\r\n")
                .expect("headers");
            std::thread::sleep(Duration::from_millis(100));
            let _ = stream.write_all(b"{\"status\":\"ok\"}");
        });
        assert!(wait_for_health(port, Duration::from_secs(3)));
        server.join().expect("server");
    }

    #[test]
    fn session_tokens_are_fresh_hex_and_unguessable() {
        let first = session_token().expect("OS randomness");
        let second = session_token().expect("OS randomness");
        assert_eq!(first.len(), 64);
        assert!(first.bytes().all(|b| b.is_ascii_hexdigit()));
        assert_ne!(first, second);
    }

    #[test]
    fn health_probe_requires_a_successful_json_answer() {
        assert!(health_response_is_ok(
            b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\n\r\n{\"status\":\"ok\",\"service\":\"vectorforge-sidecar\"}"
        ));
        assert!(!health_response_is_ok(
            b"HTTP/1.1 200 OK\r\n\r\n{\"status\":\"degraded\"}"
        ));
        assert!(!health_response_is_ok(
            b"HTTP/1.1 503 Service Unavailable\r\n\r\n"
        ));
    }
}
