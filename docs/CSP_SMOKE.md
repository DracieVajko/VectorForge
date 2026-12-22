# CSP smoke test

The desktop runs with a strict Content-Security-Policy from
`apps/desktop/src-tauri/tauri.conf.json`:

```
default-src 'self' tauri: asset: http://tauri.localhost http://asset.localhost;
img-src 'self' data: blob: asset: http://asset.localhost;
style-src 'self' 'unsafe-inline';
script-src 'self';
connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:*;
font-src 'self' data:;
object-src 'none';
base-uri 'none';
frame-ancestors 'none'
```

`style-src 'unsafe-inline'` is required because React writes `style` props
(e.g. progress widths). Scripts are never allowed inline or from `eval`.

## Automated check (runs in debug_all)

```bash
backend/.venv/Scripts/python scripts/checks/csp_smoke.py
```

It fails when:

- `script-src` lacks `'self'` or contains `'unsafe-inline'`, `'unsafe-eval'`,
  `data:`, `blob:`, `*`, `http:` or `https:`;
- `default-src` allows arbitrary remote origins;
- `connect-src` does not allow the loopback sidecar or the Tauri IPC scheme;
- `img-src` does not allow `data:`/`blob:`;
- `index.html` contains an inline script, inline event handler, `javascript:`
  URL or remote asset URL;
- a built JS chunk contains `eval(`/`new Function(`.

It writes `artifacts/csp_smoke.json`. The suite is part of the 22-suite
`scripts/debug_all.py` run. A real-engine fallback runs in the same runner:
`csp_window_smoke.py` serves `dist` with the exact CSP and loads it in a
headless Chrome/Edge engine, checking that the app rendered and no CSP
violation appeared.

## Real-window check (desktop session)

Build the debug app with the GNU toolchain used locally:

```bash
cargo +stable-x86_64-pc-windows-gnu build --manifest-path apps/desktop/src-tauri/Cargo.toml
backend/.venv/Scripts/python scripts/checks/csp_window_smoke.py
```

The script starts the app with
`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333`, waits for
WebView2's `/json` page list and records the URL/title in
`artifacts/csp_window_smoke.json`. It skips cleanly when the executable is not
built; pass `--require-window` to make that a failure.

## Manual checklist

1. Open the app after a build, open WebView2 DevTools (F12) if available.
2. Confirm the sidecar is healthy and no `Refused to ...` CSP errors appear in
   the console.
3. Reconstruct a sample with a gradient and a PNG with transparency; images,
   fonts and the canvas render.
4. Open Model Center, Jobs and Dataset Studio; confirm they load from the
   sidecar over `http://127.0.0.1:*`.
5. Search the network panel for remote hosts; only loopback sidecar traffic is
   expected.

## Recorded result

| Date | Checks | Result |
|---|---|---|
| 2026-12-11 | policy + bundle (`csp_smoke.py`) | PASS — strict `script-src`, loopback-only `connect-src`, no inline/remote bundle |
| 2026-12-11 | headless Chrome/Edge with the exact CSP (`csp_window_smoke.py`) | PASS — app rendered (18,389 DOM bytes), zero CSP violations |
| 2026-12-11 | Tauri/WebView2 window | automatic run pending a machine with the MSVC linker; the GNU build script crashes locally (`STATUS_ACCESS_VIOLATION`), so the manual Tauri check is recorded as a CI/desktop step |

The MSVC build is the CI path. A local `npx tauri build --debug` fails because
`link.exe` is absent on this machine; the GNU toolchain is used for the local
checks instead, and its Tauri build script crashes before a window exists. This
is a toolchain limitation, not an app failure. On a machine with MSVC Build
Tools, `csp_window_smoke.py` detects the built executable and performs the
WebView2 page-list check automatically.
