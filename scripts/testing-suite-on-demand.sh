#!/usr/bin/env bash
# =============================================================================
# Testing Suite On Demand — VectorForge
#
# Installs ephemeral test tooling (Playwright + axe-core) into a throwaway
# sandbox under the gitignored artifacts/ tree, runs the requested suite,
# and removes the sandbox unless --keep is passed or a suite fails.
#
# Usage:
#   ./scripts/testing-suite-on-demand.sh web       [project-dir] [url]
#   ./scripts/testing-suite-on-demand.sh api       [project-dir]
#   ./scripts/testing-suite-on-demand.sh security  [project-dir]
#   ./scripts/testing-suite-on-demand.sh all       [project-dir] [url]
#
# Modes:
#   web / ui    Build the desktop renderer against an isolated local sidecar
#               with demo data, then run Playwright + axe-core checks:
#               connection status, 0 axe violations at 375/768/1280/1920 px,
#               Settings dialog axe, tools, layer filter, annotations,
#               Model Center, Jobs approval mutation, Dataset Studio creation,
#               and live sidecar bearer-token checks. If a URL is given
#               instead, run the generic page load/axe/responsive checks.
#   api / security
#               Start an isolated loopback sidecar and run local dynamic HTTP
#               security smoke checks (auth, CORS, disabled docs, malformed
#               JSON, 32 MB body cap, path traversal, non-ASCII token).
#               This is not a penetration test; it only targets 127.0.0.1.
#   all         web + api/security.
#
# Options:
#   --keep      keep the sandbox and reports (under artifacts/testing-on-demand)
#   --headed    show the browser (web mode)
#
# Requirements:
#   web — npm, node, built frontend dependencies (apps/desktop/node_modules),
#         Python sidecar venv deps, a Chromium browser (system Edge/Chrome or
#         downloaded automatically if no system browser is found)
#   api — Python sidecar venv deps only
#
# Examples:
#   ./scripts/testing-suite-on-demand.sh web
#   ./scripts/testing-suite-on-demand.sh web . http://127.0.0.1:1420
#   ./scripts/testing-suite-on-demand.sh all --keep
# =============================================================================
set -uo pipefail

MODE="${1:-}"
PROJECT_DIR="."
URL=""
KEEP=0
HEADED=0
if [[ -n "$MODE" ]]; then
  shift
  POSITIONAL=()
  for arg in "$@"; do
    case "$arg" in
      --keep) KEEP=1 ;;
      --headed) HEADED=1 ;;
      --*) ;;
      *) POSITIONAL+=("$arg") ;;
    esac
  done
  if [[ ${#POSITIONAL[@]} -ge 1 ]]; then
    PROJECT_DIR="${POSITIONAL[0]}"
  fi
  if [[ ${#POSITIONAL[@]} -ge 2 ]]; then
    URL="${POSITIONAL[1]}"
  fi
fi

if [[ -z "$MODE" ]]; then
  sed -n '3,42p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi
if ! cd "$PROJECT_DIR" 2>/dev/null; then
  echo "Project directory not found: $PROJECT_DIR" >&2
  exit 2
fi
PROJECT_DIR="$(pwd -W 2>/dev/null || pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
ART_ROOT="$PROJECT_DIR/artifacts/testing-on-demand"
RUN_DIR="$ART_ROOT/run-$STAMP-$$"
mkdir -p "$RUN_DIR/reports"
PIDS=()
FAILED=0
RAN=()

have() { command -v "$1" >/dev/null 2>&1; }
note() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }

cleanup() {
  stop_pids
  if [[ "$KEEP" -eq 1 || "$FAILED" -ne 0 ]]; then
    echo "Run artifacts: $RUN_DIR"
  else
    rm -rf "$RUN_DIR"
  fi
}
trap cleanup EXIT

stop_pids() {
  local pid
  for pid in "${PIDS[@]:-}"; do
    [[ -n "$pid" ]] || continue
    kill "$pid" 2>/dev/null || true
  done
  for pid in "${PIDS[@]:-}"; do
    [[ -n "$pid" ]] || continue
    wait "$pid" 2>/dev/null || true
  done
  PIDS=()
}

find_python() {
  local candidate
  for candidate in \
    "$PROJECT_DIR/backend/.venv/Scripts/python.exe" \
    "$PROJECT_DIR/backend/.venv/bin/python" \
    "$(command -v python3 2>/dev/null || true)" \
    "$(command -v python 2>/dev/null || true)"; do
    [[ -n "$candidate" && -x "$candidate" ]] || continue
    if "$candidate" -c "import fastapi, uvicorn" >/dev/null 2>&1; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

free_port() {
  "$PY" - <<'PY'
import socket
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
print(sock.getsockname()[1])
sock.close()
PY
}

port_is_free() {
  "$PY" - "$1" <<'PY'
import socket, sys
sock = socket.socket()
try:
    sock.bind(("127.0.0.1", int(sys.argv[1])))
finally:
    sock.close()
PY
}

url_ok() {
  local url="$1"
  if have curl; then
    curl -fsS --max-time 2 "$url" >/dev/null 2>&1
    return $?
  fi
  "$PY" - "$url" <<'PY'
import sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=2) as response:
        raise SystemExit(0 if response.status < 400 else 1)
except Exception:
    raise SystemExit(1)
PY
}

wait_http() {
  local url="$1" tries="${2:-120}" index
  for ((index = 0; index < tries; index += 1)); do
    if url_ok "$url"; then
      return 0
    fi
    sleep 0.25
  done
  return 1
}

start_sidecar() {
  API_PORT="$(free_port)"
  API_TOKEN="$("$PY" -c 'import secrets; print(secrets.token_hex(24))')"
  local data="$RUN_DIR/data"
  mkdir -p "$data/models" "$data/projects" "$data/jobs" "$data/datasets"
  cat > "$data/catalog.json" <<'JSON'
{
  "models": [
    {"id": "embedding.bge-small-en-v1.5", "name": "BGE Small EN v1.5", "category": "embedding",
     "capabilities": ["embed.search"], "license": "MIT", "source_url": "https://example.invalid/bge.bin",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000001",
     "size_bytes": 133000000, "min_ram_gb": 8, "min_vram_gb": 0, "runtimes": ["onnx"]},
    {"id": "vision.qwen3-vl-8b", "name": "Qwen3-VL 8B", "category": "vision",
     "capabilities": ["vision.analyze", "structure.parse"], "license": "Apache-2.0",
     "source_url": "https://example.invalid/qwen3.bin",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000002",
     "size_bytes": 5200000000, "min_ram_gb": 16, "min_vram_gb": 6, "runtimes": ["gguf"]},
    {"id": "segmentation.sam2-hiera-small", "name": "SAM 2 Hiera Small", "category": "segmentation",
     "capabilities": ["mask.segment"], "license": "Apache-2.0",
     "source_url": "https://example.invalid/sam2.bin",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000003",
     "size_bytes": 1800000000, "min_ram_gb": 16, "min_vram_gb": 2, "runtimes": ["onnx"]},
    {"id": "llm.qwen2.5-7b-instruct-q4", "name": "Qwen2.5 7B Instruct Q4", "category": "llm",
     "capabilities": ["llm.chat", "plan.workflow"], "license": "Apache-2.0",
     "source_url": "https://example.invalid/qwen25.bin",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000004",
     "size_bytes": 4700000000, "min_ram_gb": 12, "min_vram_gb": 4, "runtimes": ["gguf"]}
  ]
}
JSON
  (
    cd "$PROJECT_DIR/backend" || exit 1
    VECTORFORGE_HOST=127.0.0.1 \
    VECTORFORGE_PORT="$API_PORT" \
    VECTORFORGE_SESSION_TOKEN="$API_TOKEN" \
    VECTORFORGE_MODELS_DIR="$data/models" \
    VECTORFORGE_PROJECTS_DIR="$data/projects" \
    VECTORFORGE_JOBS_DIR="$data/jobs" \
    VECTORFORGE_DATASETS_DIR="$data/datasets" \
    VECTORFORGE_MODEL_CATALOG="$data/catalog.json" \
      exec "$PY" -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port "$API_PORT" \
      > "$RUN_DIR/backend.log" 2>&1
  ) &
  API_PID=$!
  PIDS+=("$API_PID")
  if ! wait_http "http://127.0.0.1:$API_PORT/health" 120; then
    warn "Sidecar did not start; log tail:"
    tail -20 "$RUN_DIR/backend.log" 2>/dev/null || true
    return 1
  fi
  return 0
}

seed_demo_data() {
  API_BASE="http://127.0.0.1:$API_PORT" API_TOKEN="$API_TOKEN" PROJECT_DIR="$PROJECT_DIR" RUN_DIR="$RUN_DIR" \
    "$PY" - <<'PY'
import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

base = os.environ["API_BASE"]
token = os.environ["API_TOKEN"]
project = Path(os.environ["PROJECT_DIR"])
run_dir = Path(os.environ["RUN_DIR"])
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def call(method, path, data=None):
    headers = {"Authorization": f"Bearer {token}"}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")
    request = urllib.request.Request(base + path, data=body, method=method, headers=headers)
    try:
        with opener.open(request, timeout=20) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"{method} {path} -> {exc.code}: {exc.read().decode()[:240]}") from exc

logo = call("POST", "/api/v1/datasets", {"name": "Logo corpus", "description": "Brand marks and wordmarks for LoRA fine-tuning."})[1]
packaging = call("POST", "/api/v1/datasets", {"name": "Packaging line art", "description": "Monochrome packaging illustrations and labels."})[1]
sample_paths = [
    project / "testdata" / "samples" / "IMG_9038.jpg",
    project / "testdata" / "samples" / "IMG_9039.jpg",
    project / "testdata" / "samples" / "bababba5-a8c7-48cd-95c1-0c1bb8d80ca9.webp",
]
svgs = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><circle cx="200" cy="200" r="120" fill="none" stroke="#1b1f24" stroke-width="8"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><polygon points="200,50 345,320 55,320" fill="none" stroke="#1b1f24" stroke-width="8"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><rect x="80" y="120" width="240" height="160" rx="18" fill="none" stroke="#1b1f24" stroke-width="8"/></svg>',
]
prompts = [
    "Convert this logo to clean, editable SVG.",
    "Reconstruct the mark with geometric primitives only.",
    "Trace the wordmark and keep the baseline straight.",
]
for dataset, start in ((logo, 0), (packaging, 1)):
    for offset in range(2):
        index = (start + offset) % len(sample_paths)
        if not sample_paths[index].is_file():
            continue
        image = base64.b64encode(sample_paths[index].read_bytes()).decode("ascii")
        call(
            "POST",
            f"/api/v1/datasets/{dataset['id']}/samples",
            {"image": image, "svg": svgs[index], "prompt": prompts[index]},
        )

font = next(
    (
        candidate
        for candidate in (
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/Library/Fonts/Arial.ttf",
        )
        if Path(candidate).is_file()
    ),
    "",
)
params = {"text": "VECTORFORGE", "width": 220, "height": 28}
if font:
    params["fonts"] = [font]
workflow = {
    "id": "guided-refinement",
    "nodes": [
        {"id": "review", "engine": "typography.font_match", "params": params, "approval_required": True},
        {"id": "match", "engine": "typography.font_match", "inputs": ["review"], "params": params},
    ],
}
job = call("POST", "/api/v1/jobs", {"workflow": workflow, "project_id": "on-demand-demo"})[1]
deadline = time.time() + 15
status = job["status"]
while time.time() < deadline:
    status = call("GET", f"/api/v1/jobs/{job['id']}")[1]["status"]
    if status == "paused":
        break
    time.sleep(0.1)
if status != "paused":
    raise RuntimeError(f"seeded approval job did not pause (status={status})")
(run_dir / "seed.json").write_text(
    json.dumps({"dataset_id": logo["id"], "paused_job_id": job["id"]}),
    encoding="utf-8",
)
print(f"seeded datasets and paused job {job['id']}")
PY
}

write_browser_tests() {
  local pw="$RUN_DIR/pw"
  mkdir -p "$pw/tests" "$pw/reports" "$RUN_DIR/reports/screenshots"
  cat > "$pw/package.json" <<'JSON'
{"name": "vectorforge-on-demand-tests", "private": true}
JSON
  cat > "$pw/playwright.config.js" <<'EOF'
const { defineConfig } = require('@playwright/test');

module.exports = defineConfig({
  testDir: './tests',
  timeout: 90000,
  retries: 0,
  workers: 1,
  reporter: [['list'], ['html', { outputFolder: 'reports/html', open: 'never' }]],
  use: {
    headless: process.env.HEADED !== '1',
    reducedMotion: 'reduce',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    launchOptions: process.env.PW_EXECUTABLE ? { executablePath: process.env.PW_EXECUTABLE } : {},
  },
});
EOF
  cat > "$pw/tests/forge.spec.js" <<'EOF'
const fs = require('node:fs');
const path = require('node:path');
const { test, expect } = require('@playwright/test');
const axeModule = require('@axe-core/playwright');
const AxeBuilder = axeModule.default ?? axeModule;

const TARGET = process.env.TARGET_URL;
const EXPECT_APP = process.env.EXPECT_APP === '1';
const API = process.env.API_URL || '';
const TOKEN = process.env.API_TOKEN || '';
const SEED =
  process.env.SEED_FILE && fs.existsSync(process.env.SEED_FILE)
    ? JSON.parse(fs.readFileSync(process.env.SEED_FILE, 'utf8'))
    : {};
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

async function axeViolations(page) {
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  return results.violations.map((violation) => ({
    id: violation.id,
    impact: violation.impact,
    nodes: violation.nodes.map((node) => node.target),
  }));
}

test('VectorForge loads connected and passes axe at four widths', async ({ page }) => {
  test.skip(!EXPECT_APP, 'generic URL mode');
  const pageErrors = [];
  const failedResponses = [];
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  page.on('response', (response) => {
    if (response.status() >= 400) failedResponses.push(`${response.status()} ${response.url()}`);
  });

  const response = await page.goto(TARGET, { waitUntil: 'networkidle' });
  expect(response.status()).toBeLessThan(400);
  await expect(page.getByText('Engine connected', { exact: true })).toBeVisible();
  expect(pageErrors).toEqual([]);
  expect(failedResponses).toEqual([]);

  for (const width of [375, 768, 1280, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(200);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow, `horizontal overflow at ${width}px`).toBeLessThanOrEqual(1);
    expect(await axeViolations(page), `axe violations at ${width}px`).toEqual([]);
  }

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByRole('button', { name: 'Settings' }).click();
  await expect(page.getByRole('dialog', { name: 'Settings' })).toBeVisible();
  await page.waitForTimeout(350);
  expect(await axeViolations(page), 'axe violations with Settings open').toEqual([]);
  if (process.env.SCREENSHOT_DIR) {
    fs.mkdirSync(process.env.SCREENSHOT_DIR, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SCREENSHOT_DIR, 'settings.png') });
  }
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Settings' })).toBeHidden();
});

test('workspace controls and live sidecar dialogs work', async ({ page, request }) => {
  test.skip(!EXPECT_APP, 'generic URL mode');
  await page.goto(TARGET, { waitUntil: 'networkidle' });
  await expect(page.getByText('Engine connected', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Brush' }).click();
  await expect(page.getByRole('button', { name: 'Brush' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.vf-toast-host')).toContainText('Tool: Brush');
  await page.getByRole('button', { name: 'Select', exact: true }).click();

  await page.getByLabel('Filter layers').fill('word');
  await expect(page.getByRole('button', { name: 'Wordmark', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Outer circle', exact: true })).toBeHidden();
  await page.getByLabel('Filter layers').fill('');

  await page.getByRole('button', { name: 'Outer circle', exact: true }).click();
  for (const option of ['Circle / Ellipse', 'Independent object', 'Should be symmetrical', 'Refine geometry']) {
    await page.getByRole('button', { name: option, exact: true }).click();
  }
  await page.getByRole('button', { name: 'Confirm annotation' }).click();
  await expect(page.getByText('4 annotation(s) recorded for Outer circle')).toBeVisible();

  await page.getByRole('button', { name: 'Model Center' }).click();
  await expect(page.getByRole('dialog', { name: 'Model Center' })).toBeVisible();
  await expect(page.getByText('Available models (4)')).toBeVisible();
  await expect(page.getByText('BGE Small EN v1.5')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Model Center' })).toBeHidden();

  await page.getByRole('button', { name: 'Jobs' }).click();
  await expect(page.getByRole('dialog', { name: 'Workflow Jobs' })).toBeVisible();
  await expect(page.getByText('guided-refinement').first()).toBeVisible();
  await page.getByRole('button', { name: 'Approve', exact: true }).click();
  await expect
    .poll(
      async () => {
        const response = await request.get(`${API}/api/v1/jobs/${SEED.paused_job_id}`, {
          headers: { Authorization: `Bearer ${TOKEN}` },
        });
        return (await response.json()).status;
      },
      { timeout: 15000 },
    )
    .not.toBe('paused');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Workflow Jobs' })).toBeHidden();

  await page.getByRole('button', { name: 'Datasets' }).click();
  await expect(page.getByRole('dialog', { name: 'Dataset Studio' })).toBeVisible();
  await expect(page.getByText('Logo corpus').first()).toBeVisible();
  await page.getByLabel('New dataset').fill('On-demand QA');
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  await expect(page.getByText('Created On-demand QA.')).toBeVisible();
  const datasets = await request.get(`${API}/api/v1/datasets`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
  });
  expect(datasets.status()).toBe(200);
  expect((await datasets.json()).datasets.some((item) => item.name === 'On-demand QA')).toBe(true);
  await page.keyboard.press('Escape');
});

test('live sidecar rejects missing and wrong bearer tokens', async ({ request }) => {
  test.skip(!EXPECT_APP, 'generic URL mode');
  expect((await request.get(`${API}/api/v1/projects`)).status()).toBe(401);
  expect(
    (
      await request.get(`${API}/api/v1/projects`, {
        headers: { Authorization: 'Bearer wrong-token-wrong-token' },
      })
    ).status(),
  ).toBe(401);
  const allowed = await request.get(`${API}/api/v1/projects`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
  });
  expect(allowed.status()).toBe(200);
});

test('generic URL loads, is accessible and does not overflow', async ({ page }) => {
  test.skip(EXPECT_APP, 'local VectorForge mode');
  const pageErrors = [];
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  const response = await page.goto(TARGET, { waitUntil: 'networkidle' });
  expect(response.status()).toBeLessThan(400);
  expect(pageErrors).toEqual([]);
  for (const width of [390, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(200);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow, `horizontal overflow at ${width}px`).toBeLessThanOrEqual(1);
    expect(await axeViolations(page), `axe violations at ${width}px`).toEqual([]);
  }
});
EOF
}

run_browser_suite() {
  local pw="$RUN_DIR/pw"
  write_browser_tests
  note "Installing ephemeral Playwright + axe-core in $pw"
  (
    cd "$pw" || exit 1
    "$NPM" install --no-audit --no-fund @playwright/test @axe-core/playwright \
      > "$RUN_DIR/reports/pw-install.log" 2>&1
  ) || {
    warn "npm install for Playwright failed; see $RUN_DIR/reports/pw-install.log"
    tail -10 "$RUN_DIR/reports/pw-install.log" 2>/dev/null || true
    return 1
  }

  local browser="" pw_env=()
  browser="$(find_browser)"
  if [[ -n "$browser" ]]; then
    echo "Using system browser: $browser"
  else
    note "No system Chromium/Edge/Chrome found; downloading ephemeral Chromium"
    pw_env=(PLAYWRIGHT_BROWSERS_PATH="$pw/browsers")
    env "${pw_env[@]}" "$pw/node_modules/.bin/playwright" install chromium \
      > "$RUN_DIR/reports/pw-browser-install.log" 2>&1 || {
      warn "Playwright Chromium download failed; install a system browser or rerun with network access"
      tail -10 "$RUN_DIR/reports/pw-browser-install.log" 2>/dev/null || true
      return 1
    }
  fi

  local target="$1" expect_app="$2"
  note "Running Playwright + axe-core browser suite against $target"
  (
    cd "$pw" || exit 1
    TARGET_URL="$target" \
    EXPECT_APP="$expect_app" \
    API_URL="${API_BASE:-}" \
    API_TOKEN="${API_TOKEN:-}" \
    SEED_FILE="$RUN_DIR/seed.json" \
    SCREENSHOT_DIR="$RUN_DIR/reports/screenshots" \
    HEADED="$HEADED" \
    PW_EXECUTABLE="$browser" \
    PLAYWRIGHT_BROWSERS_PATH="${pw_env[0]:-}" \
      "$pw/node_modules/.bin/playwright" test --reporter=list,html
  )
  local rc=$?
  if [[ -d "$pw/reports" ]]; then
    cp -r "$pw/reports" "$RUN_DIR/reports/pw" 2>/dev/null || true
  fi
  return $rc
}

run_web_local() {
  if ! have "$NPM"; then
    warn "npm/node not found — cannot run web suite"
    return 1
  fi
  if [[ ! -d "$PROJECT_DIR/apps/desktop/node_modules" ]]; then
    warn "apps/desktop/node_modules missing — run 'npm install' in apps/desktop first"
    return 1
  fi
  if ! port_is_free 1420; then
    warn "Port 1420 is already in use; stop the running Vite/UI process and retry (CORS allows only the desktop origins)"
    return 1
  fi
  if ! start_sidecar; then
    return 1
  fi
  seed_demo_data || {
    warn "Could not seed isolated demo data"
    stop_pids
    return 1
  }

  note "Building desktop renderer with isolated sidecar URL and token"
  (
    cd "$PROJECT_DIR/apps/desktop" || exit 1
    VITE_SIDECAR_URL="http://127.0.0.1:$API_PORT" \
    VITE_SIDECAR_TOKEN="$API_TOKEN" \
      "$NPM" run build
  ) > "$RUN_DIR/ui-build.log" 2>&1 || {
    warn "Desktop renderer build failed:"
    tail -20 "$RUN_DIR/ui-build.log" 2>/dev/null || true
    stop_pids
    return 1
  }

  (
    cd "$PROJECT_DIR/apps/desktop/dist" || exit 1
    exec "$PY" -m http.server 1420 --bind 127.0.0.1 > "$RUN_DIR/ui.log" 2>&1
  ) &
  local ui_pid=$!
  PIDS+=("$ui_pid")
  if ! wait_http "http://127.0.0.1:1420/" 80; then
    warn "Static renderer server did not start"
    tail -10 "$RUN_DIR/ui.log" 2>/dev/null || true
    stop_pids
    return 1
  fi

  API_BASE="http://127.0.0.1:$API_PORT"
  RAN+=("web(local sidecar)")
  run_browser_suite "http://127.0.0.1:1420/" 1
  local rc=$?
  stop_pids
  return $rc
}

run_web_generic() {
  if ! have "$NPM"; then
    warn "npm/node not found — cannot run web suite"
    return 1
  fi
  RAN+=("web(external URL)")
  EXPECT_APP=0 run_browser_suite "$URL" 0
}

run_api_local() {
  start_sidecar || return 1
  RAN+=("api/security(local sidecar)")
  note "Running local loopback HTTP security smoke checks"
  local rc=0
  "$PY" "$PROJECT_DIR/scripts/tools/http_security_smoke.py" \
    --base-url "http://127.0.0.1:$API_PORT" --token "$API_TOKEN" \
    2>&1 | tee "$RUN_DIR/reports/http-security.txt" || rc=1
  stop_pids
  return $rc
}

PY="$(find_python || true)"
if [[ -z "${PY:-}" ]]; then
  warn "No Python environment with fastapi + uvicorn found (expected backend/.venv or python3 + deps)"
  FAILED=1
  exit 1
fi

NPM="npm"
if command -v npm >/dev/null 2>&1; then
  NPM="$(command -v npm)"
elif command -v npm.cmd >/dev/null 2>&1; then
  NPM="$(command -v npm.cmd)"
fi

find_browser() {
  local candidate
  if [[ -n "${PLAYWRIGHT_BROWSER_PATH:-}" && -f "$PLAYWRIGHT_BROWSER_PATH" ]]; then
    echo "$PLAYWRIGHT_BROWSER_PATH"
    return 0
  fi
  for candidate in \
    "/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
    "/c/Program Files/Microsoft/Edge/Application/msedge.exe" \
    "/c/Program Files/Google/Chrome/Application/chrome.exe" \
    "/c/Program Files (x86)/Google/Chrome/Application/chrome.exe" \
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
    "/usr/bin/google-chrome" \
    "/usr/bin/chromium" \
    "/usr/bin/chromium-browser"; do
    if [[ -f "$candidate" || -x "$candidate" ]]; then
      echo "$candidate"
      return 0
    fi
  done
  return 0
}

case "$MODE" in
  web|ui)
    if [[ -n "$URL" ]]; then
      run_web_generic || FAILED=1
    else
      run_web_local || FAILED=1
    fi
    ;;
  api|security)
    run_api_local || FAILED=1
    ;;
  all)
    if [[ -n "$URL" ]]; then
      run_web_generic || FAILED=1
    else
      run_web_local || FAILED=1
    fi
    run_api_local || FAILED=1
    ;;
  *)
    echo "Usage: $0 {web|api|security|all} [project-dir] [url] [--keep] [--headed]" >&2
    exit 2
    ;;
esac

echo
echo "Modes run: ${RAN[*]:-none}"
if [[ "$FAILED" -ne 0 ]]; then
  echo "RESULT: FAILURES"
  exit 1
fi
echo "RESULT: OK"
