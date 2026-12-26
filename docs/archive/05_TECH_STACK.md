# 05 — Technology Stack

## Recommended baseline

| Layer | Choice | Reason |
|---|---|---|
| Desktop shell | Tauri 2 + Rust | Native packaging, OS integration, small shell |
| UI | React + TypeScript + Vite | Rich interactive editor |
| Styling | Tailwind CSS + accessible component primitives | Consistent UI |
| State | Zustand | Local editor state |
| Server/cache state | TanStack Query | Async jobs and API state |
| Canvas | SVG DOM as source of truth | Editable native vector objects |
| Interaction overlay | SVG overlay; optional Konva/Fabric for selected tools | Selection and annotation |
| Graph UI | React Flow (optional) | Object relationships |
| Backend/worker | Python 3.12+ | CV, AI and geometry ecosystem |
| API/schema | Pydantic + typed JSON contracts | Strict validation |
| Local metadata | SQLite | Single-user desktop |
| Cloud metadata | PostgreSQL | Optional multi-user services |
| Image processing | OpenCV, Pillow, NumPy, scikit-image | Raster processing |
| Geometry | Shapely, SciPy, svgpathtools | Shape operations and optimization |
| Vectorization | VTracer, Potrace (optional) | Initial candidate generation |
| OCR | PaddleOCR or another evaluated OCR backend | Text detection/recognition |
| Segmentation | SAM-family model or alternative | Promptable masks |
| LLM/VLM | Pluggable providers | Reasoning and scene interpretation |
| Training | PyTorch, Transformers, PEFT, TRL | Optional adapter training |
| PDF | ReportLab or HTML-to-PDF evaluated pipeline | Brand manuals |
| Packaging | Tauri bundler + per-platform CI | Installers |

## Why Tauri, not a web app

The product is a desktop application. Tauri bundles the frontend assets and opens them inside the OS webview hosted by a native application. This is a desktop UI, not a website served to a browser. The app must not require users to start a local web server or open a browser tab.

A native canvas/editor can use SVG and browser-engine rendering inside the desktop webview. Heavy compute remains in a Python worker or native libraries.

## Python runtime packaging

Do not require the user to install Python. Bundle a Python worker as a platform-specific executable using a packaging approach such as PyInstaller, Nuitka or an embedded Python distribution. Select one after proving compatibility with:
- OpenCV and native libraries.
- PyTorch/GPU acceleration.
- Model runtime dependencies.
- macOS signing and notarization.
- Linux shared-library compatibility.
- Windows DLL search and runtime dependencies.

Tauri supports bundled sidecar executables. Build one sidecar artifact per OS/architecture target. Do not assume one binary works on every platform.

## Native libraries and GPU

Use a capability-based backend:
- CPU baseline available on all supported systems.
- NVIDIA CUDA path where compatible.
- Apple Silicon acceleration path evaluated separately (Metal/MPS).
- AMD/Intel GPU support only where the chosen runtime supports it reliably.
- External Ollama/LM Studio endpoint as an optional route.

Avoid hard dependencies on CUDA in the base app. GPU support is an optional acceleration layer.

## Alternatives considered

- Electron: mature ecosystem but generally heavier runtime footprint; keep as fallback if Tauri integration blocks required editor capabilities.
- Qt/PySide: strong native UI and Python integration, but frontend ecosystem and distribution trade-offs differ.
- Pure web app: rejected as primary product because user explicitly wants installed desktop applications and offline/local workflows.
- Browser-only UI: rejected.
