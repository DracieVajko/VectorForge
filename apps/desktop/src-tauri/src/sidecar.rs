//! Python sidecar supervision.
//!
//! Dev mode spawns `python -m uvicorn` on a free loopback port with a
//! per-session token, waits until the port accepts connections, and kills the
//! process when the desktop app exits.
//!
//! Production will bundle the sidecar executable and resolve it from the
//! Tauri resource directory instead of using a system Python.
//!
//! NOTE: this file cannot be compiled on machines without MSVC build tools
//! (see docs/superpowers/plans); CI verifies it on GitHub runners.

use std::io;
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// Owns the sidecar process. Managed as Tauri state.
pub struct SidecarHandle {
    child: Mutex<Option<Child>>,
    pub port: u16,
    pub token: String,
}

impl SidecarHandle {
    /// Kill and reap the sidecar process, if it is still running.
    pub fn shutdown(&self) {
        let mut guard = self.child.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn free_port() -> io::Result<u16> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    Ok(listener.local_addr()?.port())
}

/// Session token for the local API.
///
/// Uses `RandomState`, which is seeded from OS entropy. This is adequate for
/// a dev-mode token; the packaged sidecar will receive a CSPRNG token from the
/// installer runtime instead.
fn session_token() -> String {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};

    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);

    let mut first = RandomState::new().build_hasher();
    first.write_u128(nanos);
    let mut second = RandomState::new().build_hasher();
    second.write_u32(std::process::id());
    format!("{:016x}{:016x}", first.finish(), second.finish())
}

fn wait_for_port(port: u16, timeout: Duration) -> bool {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_ok() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    false
}

/// Start the dev sidecar. Returns `None` when Python or the backend is not
/// available; the UI then runs in offline mode instead of crashing.
pub fn start_dev_sidecar() -> Option<SidecarHandle> {
    let port = free_port().ok()?;
    let token = session_token();
    let backend_dir = std::env::var("VECTORFORGE_BACKEND_DIR").unwrap_or_else(|_| "backend".into());
    let python = std::env::var("VECTORFORGE_PYTHON").unwrap_or_else(|_| "python".into());
    let port_arg = port.to_string();

    let child = Command::new(python)
        .args([
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            &port_arg,
        ])
        .current_dir(backend_dir)
        .env("VECTORFORGE_SESSION_TOKEN", &token)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;

    let handle = SidecarHandle {
        child: Mutex::new(Some(child)),
        port,
        token,
    };
    if wait_for_port(port, Duration::from_secs(15)) {
        Some(handle)
    } else {
        handle.shutdown();
        None
    }
}
