"""Local dark-mode Web UI ('captionflow studio') using Python stdlib http.server."""

from __future__ import annotations

import base64
import io
import json
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .exporter import export_gif, export_mp4, export_webm_alpha
from .models import RenderConfig
from .parsers import parse_captions
from .renderer import render_frame
from .styles import list_styles

DEFAULT_SAMPLE_SRT = """1
00:00:00,000 --> 00:00:03,400
[DR. VANCE] Beneath three meters of volcanic ash, the archive survived intact.

2
00:00:03,500 --> 00:00:06,800
[NARRATOR] Every word was carved to outlast an empire.
"""

STUDIO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>captionflow studio</title>
<style>
  :root {
    --bg: #0b0e14;
    --panel: #121722;
    --panel-2: #181f2e;
    --border: #263044;
    --text: #e6edf7;
    --muted: #8b98b2;
    --accent: #38bdf8;
    --accent-2: #f59e0b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    background: var(--bg);
    color: var(--text);
    display: grid;
    grid-template-rows: 54px 1fr;
    height: 100vh;
    overflow: hidden;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 20px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }
  .brand { font-weight: 700; letter-spacing: 0.04em; font-size: 15px; display: flex; align-items: center; gap: 10px; }
  .pill { font-size: 11px; padding: 2px 8px; border-radius: 99px; background: rgba(56,189,248,0.14); color: var(--accent); border: 1px solid rgba(56,189,248,0.3); }
  main {
    display: grid;
    grid-template-columns: 390px 1fr;
    height: 100%;
    overflow: hidden;
  }
  .sidebar {
    background: var(--panel);
    border-right: 1px solid var(--border);
    padding: 16px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  label { display: block; font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin-bottom: 6px; }
  textarea, select, input[type="text"], input[type="number"] {
    width: 100%;
    background: var(--panel-2);
    border: 1px solid var(--border);
    color: var(--text);
    border-radius: 8px;
    padding: 9px 10px;
    font-size: 13px;
    outline: none;
  }
  textarea { font-family: "IBM Plex Mono", ui-monospace, monospace; min-height: 170px; resize: vertical; line-height: 1.45; }
  textarea:focus, select:focus, input:focus { border-color: var(--accent); }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 8px; }
  button {
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: var(--accent); color: #071019; border-color: var(--accent); }
  button.primary:hover { filter: brightness(1.08); }
  .stage {
    display: flex;
    flex-direction: column;
    padding: 20px;
    gap: 14px;
    overflow: hidden;
  }
  .viewport {
    flex: 1;
    background:
      radial-gradient(circle at 20% 20%, rgba(56,189,248,0.10), transparent 45%),
      radial-gradient(circle at 80% 80%, rgba(245,158,11,0.08), transparent 45%),
      repeating-conic-gradient(#131823 0% 25%, #0e131c 0% 50%) 50% / 24px 24px;
    border: 1px solid var(--border);
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    position: relative;
  }
  .viewport img { max-width: 96%; max-height: 96%; border-radius: 6px; box-shadow: 0 20px 50px rgba(0,0,0,0.55); }
  .scrubber {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 16px;
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .scrubber input[type="range"] { flex: 1; accent-color: var(--accent); }
  .mono { font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 12px; color: var(--muted); }
  #status { font-size: 12px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="brand">captionflow <span class="pill">studio v1.0</span></div>
  <div id="status">Ready</div>
</header>
<main>
  <aside class="sidebar">
    <div>
      <label>Captions (SRT / VTT / JSON)</label>
      <textarea id="captions"></textarea>
    </div>
    <div class="row">
      <div>
        <label>Style</label>
        <select id="style"></select>
      </div>
      <div>
        <label>Aspect Ratio</label>
        <select id="aspect">
          <option value="1280x720">16:9 HD (1280x720)</option>
          <option value="1920x1080">16:9 Full HD (1920x1080)</option>
          <option value="720x1280">9:16 Vertical (720x1280)</option>
          <option value="1080x1080">1:1 Square (1080x1080)</option>
        </select>
      </div>
    </div>
    <div class="row">
      <div>
        <label>Accent Color (optional)</label>
        <input type="text" id="accent" placeholder="#38BDF8" />
      </div>
      <div>
        <label>Safe Zone Guide</label>
        <select id="safezone">
          <option value="0">Off</option>
          <option value="1">Show Guide</option>
        </select>
      </div>
    </div>
    <div>
      <label>Export</label>
      <div class="btn-row">
        <button class="primary" onclick="refreshPreview()">Render Frame</button>
        <button onclick="downloadExport('png')">PNG</button>
        <button onclick="downloadExport('gif')">GIF</button>
        <button onclick="downloadExport('webm')">WebM Alpha</button>
        <button onclick="downloadExport('mp4')">MP4</button>
      </div>
    </div>
  </aside>
  <section class="stage">
    <div class="viewport">
      <img id="preview" alt="Live caption preview" />
    </div>
    <div class="scrubber">
      <span class="mono" id="timeLabel">0.80s</span>
      <input type="range" id="timeSlider" min="0" max="6.8" step="0.05" value="1.45" />
      <span class="mono" id="durLabel">6.80s</span>
    </div>
  </section>
</main>
<script>
const sampleSrt = __SAMPLE_SRT__;
document.getElementById("captions").value = sampleSrt;
let timer = null;

async function init() {
  const res = await fetch("/api/styles");
  const styles = await res.json();
  const sel = document.getElementById("style");
  for (const s of styles) {
    const opt = document.createElement("option");
    opt.value = s.name;
    opt.textContent = s.label + " (" + s.category + ")";
    sel.appendChild(opt);
  }
  await refreshPreview();
}

function payload() {
  const [w, h] = document.getElementById("aspect").value.split("x").map(Number);
  return {
    content: document.getElementById("captions").value,
    style: document.getElementById("style").value,
    width: w,
    height: h,
    t: parseFloat(document.getElementById("timeSlider").value),
    accent_color: document.getElementById("accent").value.trim() || null,
    show_safe_zone: document.getElementById("safezone").value === "1"
  };
}

async function refreshPreview() {
  const status = document.getElementById("status");
  status.textContent = "Rendering...";
  try {
    const res = await fetch("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload())
    });
    const data = await res.json();
    if (!res.ok) { status.textContent = "Error: " + (data.error || res.status); return; }
    document.getElementById("preview").src = "data:image/png;base64," + data.image_base64;
    const slider = document.getElementById("timeSlider");
    if (data.duration > 0) {
      slider.max = data.duration.toFixed(2);
      document.getElementById("durLabel").textContent = data.duration.toFixed(2) + "s";
    }
    document.getElementById("timeLabel").textContent = parseFloat(slider.value).toFixed(2) + "s";
    status.textContent = data.cues + " cues | " + data.style;
  } catch (e) {
    status.textContent = "Error: " + e.message;
  }
}

async function downloadExport(fmt) {
  const status = document.getElementById("status");
  status.textContent = "Exporting " + fmt.toUpperCase() + "...";
  try {
    const body = { ...payload(), format: fmt };
    const res = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      status.textContent = "Export failed: " + (err.error || res.status);
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "captionflow-" + body.style + "." + fmt;
    a.click();
    URL.revokeObjectURL(url);
    status.textContent = "Exported " + fmt.toUpperCase();
  } catch (e) {
    status.textContent = "Export error: " + e.message;
  }
}

function scheduleRefresh() {
  clearTimeout(timer);
  timer = setTimeout(refreshPreview, 120);
}

for (const id of ["captions", "style", "aspect", "accent", "safezone", "timeSlider"]) {
  document.getElementById(id).addEventListener("input", scheduleRefresh);
}
init();
</script>
</body>
</html>
"""


def _build_config_from_payload(data: dict[str, Any]) -> RenderConfig:
    width = max(160, min(3840, int(data.get("width", 1280))))
    height = max(160, min(3840, int(data.get("height", 720))))
    style = str(data.get("style", "docu-clean"))
    accent = data.get("accent_color") or None
    show_safe = bool(data.get("show_safe_zone", False))
    fps = float(data.get("fps", 24.0))
    return RenderConfig(
        width=width,
        height=height,
        fps=fps,
        style=style,
        accent_color=accent,
        show_safe_zone=show_safe,
        supersample=2,
        background_color=(14, 18, 28, 255) if not data.get("transparent", False) else (0, 0, 0, 0),
    )


def create_studio_handler(initial_content: str | None = None):
    sample = initial_content if initial_content is not None else DEFAULT_SAMPLE_SRT
    html_bytes = STUDIO_HTML.replace("__SAMPLE_SRT__", json.dumps(sample)).encode("utf-8")

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, obj: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            if self.path in {"/", "/index.html"}:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if self.path == "/api/styles":
                styles_data = [
                    {
                        "name": s.name,
                        "label": s.label,
                        "description": s.description,
                        "category": s.category,
                        "default_aspect": s.default_aspect,
                    }
                    for s in list_styles()
                ]
                self._send_json(styles_data)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            try:
                data = self._read_json()
                content = str(data.get("content", ""))
                track = parse_captions(content)

                if self.path == "/api/inspect":
                    self._send_json(track.to_dict())
                    return

                if self.path == "/api/preview":
                    cfg = _build_config_from_payload(data)
                    t = float(data.get("t", 0.5))
                    img = render_frame(track, t, cfg)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    self._send_json(
                        {
                            "image_base64": b64,
                            "duration": track.duration,
                            "cues": len(track.cues),
                            "style": cfg.style,
                        }
                    )
                    return

                if self.path == "/api/export":
                    fmt = str(data.get("format", "png")).lower()
                    cfg = _build_config_from_payload(data)
                    if fmt == "png":
                        t = float(data.get("t", 0.5))
                        img = render_frame(track, t, cfg)
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        raw = buf.getvalue()
                        ctype = "image/png"
                    else:
                        with tempfile.TemporaryDirectory() as td:
                            out = Path(td) / f"export.{fmt}"
                            if fmt == "gif":
                                export_gif(track, out, cfg)
                                ctype = "image/gif"
                            elif fmt == "webm":
                                export_webm_alpha(track, out, cfg)
                                ctype = "video/webm"
                            elif fmt == "mp4":
                                export_mp4(track, out, cfg)
                                ctype = "video/mp4"
                            else:
                                self._send_json(
                                    {"error": f"Unsupported format {fmt!r}"},
                                    status=HTTPStatus.BAD_REQUEST,
                                )
                                return
                            raw = out.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    return StudioHandler


def create_studio_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    initial_content: str | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer for captionflow studio."""
    handler_cls = create_studio_handler(initial_content=initial_content)
    return ThreadingHTTPServer((host, port), handler_cls)


def run_studio(
    host: str = "127.0.0.1",
    port: int = 8765,
    input_path: str | Path | None = None,
) -> None:
    """Start the local captionflow studio server until interrupted."""
    initial = Path(input_path).read_text(encoding="utf-8") if input_path else None
    server = create_studio_server(host=host, port=port, initial_content=initial)
    actual_port = server.server_address[1]
    print(f"captionflow studio running at http://{host}:{actual_port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
