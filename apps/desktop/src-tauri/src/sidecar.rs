//! Python sidecar supervision.
//!
//! Packaged builds start the bundled `vectorforge-sidecar` executable that sits
//! next to the desktop binary, together with the native `vectorforge` geometry
//! CLI. Development builds spawn `python -m uvicorn` from the checkout instead.
//! Either way the sidecar gets a free loopback port and a per-session token,
//! and is killed when the desktop app exits.

use std::fs::OpenOptions;
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex, MutexGuard};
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

/// What the window may know about the sidecar.
#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Phase {
    Starting,
    Ready,
    Failed,
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct SidecarInfo {
    pub status: Phase,
    pub port: u16,
    /// Present only while the sidecar answers.
    pub token: Option<String>,
}

struct State {
    child: Option<Child>,
    phase: Phase,
    port: u16,
    token: String,
    /// Counts starts, so an old waiting thread cannot report on a new process.
    generation: u64,
    closed: bool,
}

/// Owns the sidecar process. Managed as Tauri state.
pub struct Sidecar {
    state: Mutex<State>,
}

impl Sidecar {
    pub fn new() -> Self {
        Self {
            state: Mutex::new(State {
                child: None,
                phase: Phase::Starting,
                port: 0,
                token: String::new(),
                generation: 0,
                closed: false,
            }),
        }
    }

    fn lock(&self) -> MutexGuard<'_, State> {
        self.state
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    pub fn info(&self) -> SidecarInfo {
        let mut state = self.lock();
        if state.phase == Phase::Ready {
            // Notice a process that ended by itself.
            let ended = match state.child.as_mut() {
                Some(child) => !matches!(child.try_wait(), Ok(None)),
                None => true,
            };
            if ended {
                state.phase = Phase::Failed;
            }
        }
        SidecarInfo {
            status: state.phase,
            port: state.port,
            token: (state.phase == Phase::Ready).then(|| state.token.clone()),
        }
    }

    /// Start (or start again) in the background; the window opens at once.
    pub fn start(self: &Arc<Self>, data_dir: PathBuf) {
        let generation = {
            let mut state = self.lock();
            state.generation += 1;
            state.phase = Phase::Starting;
            if let Some(mut old) = state.child.take() {
                terminate_tree(&mut old);
            }
            state.generation
        };
        let sidecar = Arc::clone(self);
        std::thread::spawn(move || {
            let ready = sidecar.launch(&data_dir, generation);
            let mut state = sidecar.lock();
            if state.generation != generation {
                return;
            }
            state.phase = if ready { Phase::Ready } else { Phase::Failed };
            if !ready {
                if let Some(mut child) = state.child.take() {
                    terminate_tree(&mut child);
                }
            }
        });
    }

    fn launch(&self, data_dir: &Path, generation: u64) -> bool {
        let Some((child, port, token)) = spawn_sidecar(data_dir) else {
            return false;
        };
        {
            let mut state = self.lock();
            if state.closed || state.generation != generation {
                let mut child = child;
                terminate_tree(&mut child);
                return false;
            }
            state.child = Some(child);
            state.port = port;
            state.token = token;
        }
        wait_for_health(port, STARTUP_TIMEOUT, || {
            let mut state = self.lock();
            state.generation == generation
                && state
                    .child
                    .as_mut()
                    .is_some_and(|child| matches!(child.try_wait(), Ok(None)))
        })
    }

    /// Terminate the whole sidecar process tree and reap it.
    pub fn shutdown(&self) {
        let mut state = self.lock();
        state.closed = true;
        state.phase = Phase::Failed;
        if let Some(mut child) = state.child.take() {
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
///
/// Gives up early when `alive` says that the process has ended.
fn wait_for_health(port: u16, timeout: Duration, mut alive: impl FnMut() -> bool) -> bool {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline && alive() {
        if let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(200)) {
            let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
            let request = b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
            if stream.write_all(request).is_ok()
                && health_response_is_ok(&read_health_response(&mut stream, deadline))
            {
                return true;
            }
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    false
}

/// Output of the sidecar process. A file above the limit becomes `.old`, which
/// the sidecar deletes together with other old logs.
fn sidecar_log(data_dir: &Path) -> Option<std::fs::File> {
    const LIMIT: u64 = 1024 * 1024;
    let logs = data_dir.join("logs");
    std::fs::create_dir_all(&logs).ok()?;
    let current = logs.join("sidecar.log");
    if std::fs::metadata(&current).is_ok_and(|file| file.len() > LIMIT) {
        let _ = std::fs::rename(&current, logs.join("sidecar.log.old"));
    }
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(current)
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

/// Programs started from an AppImage must not load the libraries packed in it.
pub fn without_bundled_libraries(command: &mut Command) {
    if std::env::var_os("APPIMAGE").is_some() {
        command.env_remove("LD_LIBRARY_PATH");
    }
}

/// Spawn the sidecar on a free loopback port with a fresh token. `None` when
/// neither the bundled executable nor a Python backend can be started.
fn spawn_sidecar(data_dir: &Path) -> Option<(Child, u16, String)> {
    let _ = std::fs::create_dir_all(data_dir);
    let port = free_port().ok()?;
    let token = session_token()?;
    let port_arg = port.to_string();

    let mut command = sidecar_command(&port_arg)?;
    command
        // The Python sidecar resolves all of its paths from this same root.
        .env("VECTORFORGE_USER_DATA_DIR", data_dir)
        .env("VECTORFORGE_HOST", "127.0.0.1")
        .env("VECTORFORGE_PORT", &port_arg)
        .env("VECTORFORGE_SESSION_TOKEN", &token)
        .stdin(Stdio::null());
    without_bundled_libraries(&mut command);
    match sidecar_log(data_dir).and_then(|file| Some((file.try_clone().ok()?, file))) {
        Some((output, errors)) => command.stdout(output).stderr(errors),
        None => command.stdout(Stdio::null()).stderr(Stdio::null()),
    };
    configure_child(&mut command);
    match command.spawn() {
        Ok(child) => Some((child, port, token)),
        Err(error) => {
            eprintln!("VectorForge: the engine could not be started: {error}");
            None
        }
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
        assert!(wait_for_health(port, Duration::from_secs(3), || true));
        server.join().expect("server");
    }

    #[test]
    fn health_probe_stops_when_the_process_ends() {
        let started = std::time::Instant::now();
        assert!(!wait_for_health(1, Duration::from_secs(30), || false));
        assert!(started.elapsed() < Duration::from_secs(5));
    }

    #[test]
    fn token_is_not_handed_out_before_the_sidecar_answers() {
        let info = super::Sidecar::new().info();
        assert_eq!(info.status, super::Phase::Starting);
        assert!(info.token.is_none());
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
