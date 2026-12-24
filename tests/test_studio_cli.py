"""Tests for the local Studio Web UI server and CLI subcommands."""

from __future__ import annotations

import base64
import json
import threading
import urllib.request
from pathlib import Path

from captionflow.cli import main
from captionflow.studio import create_studio_server


def test_studio_endpoints() -> None:
    server = create_studio_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/") as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "captionflow studio" in html

        with urllib.request.urlopen(f"{base}/api/styles") as resp:
            styles = json.loads(resp.read().decode("utf-8"))
            assert len(styles) >= 6
            assert any(s["name"] == "docu-clean" for s in styles)

        req = urllib.request.Request(
            f"{base}/api/preview",
            data=json.dumps(
                {
                    "content": "1\n00:00:00,000 --> 00:00:02,000\nLive preview test\n",
                    "style": "word-pop",
                    "width": 320,
                    "height": 180,
                    "t": 0.9,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["cues"] == 1
            raw_png = base64.b64decode(payload["image_base64"])
            assert raw_png.startswith(b"\x89PNG")
    finally:
        server.shutdown()
        server.server_close()


def test_cli_styles_inspect_preview_render(tmp_path: Path, capsys) -> None:
    assert main(["styles"]) == 0
    out_styles = capsys.readouterr().out
    assert "docu-clean" in out_styles
    assert "shorts-bold" in out_styles

    srt_file = tmp_path / "demo.srt"
    srt_file.write_text(
        "1\n00:00:00,000 --> 00:00:00,600\n[HOST] CLI test caption.\n", encoding="utf-8"
    )

    assert main(["inspect", str(srt_file)]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert len(inspected["cues"]) == 1
    assert inspected["cues"][0]["speaker"] == "HOST"

    png_out = tmp_path / "frame.png"
    assert (
        main(
            [
                "preview",
                str(srt_file),
                "-o",
                str(png_out),
                "--style",
                "speaker-badge",
                "--width",
                "320",
                "--height",
                "180",
                "--supersample",
                "1",
            ]
        )
        == 0
    )
    assert png_out.exists()

    gif_out = tmp_path / "anim.gif"
    assert (
        main(
            [
                "render",
                str(srt_file),
                "-o",
                str(gif_out),
                "--style",
                "word-pop",
                "--width",
                "320",
                "--height",
                "180",
                "--fps",
                "5",
                "--supersample",
                "1",
            ]
        )
        == 0
    )
    assert gif_out.exists()
