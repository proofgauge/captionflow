"""Font discovery and script-aware (Latin + CJK) font resolution."""

from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .parsers import has_cjk

_SEARCH_DIRS = [
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".local/share/fonts",
    Path.home() / ".fonts",
    Path("/System/Library/Fonts"),
    Path("/Library/Fonts"),
]

# Ordered candidate filenames per role
_LATIN_CANDIDATES: dict[str, list[str]] = {
    "sans": [
        "Inter-VariableFont_opsz,wght.ttf",
        "IBMPlexSans-VariableFont_wdth,wght.ttf",
        "Montserrat-VariableFont_wght.ttf",
        "NotoSans-VariableFont_wdth,wght.ttf",
        "Roboto-VariableFont_wdth,wght.ttf",
        "DejaVuSans-Bold.ttf",
        "DejaVuSans.ttf",
    ],
    "display": [
        "Montserrat-VariableFont_wght.ttf",
        "ArchivoBlack-Regular.ttf",
        "Oswald-VariableFont_wght.ttf",
        "Anton-Regular.ttf",
        "Inter-VariableFont_opsz,wght.ttf",
        "DejaVuSans-Bold.ttf",
    ],
    "mono": [
        "IBMPlexMono-SemiBold.ttf",
        "IBMPlexMono-Bold.ttf",
        "IBMPlexMono-Regular.ttf",
        "RobotoMono-VariableFont_wght.ttf",
        "DejaVuSansMono-Bold.ttf",
        "DejaVuSansMono.ttf",
    ],
    "serif": [
        "IBMPlexSerif-SemiBold.ttf",
        "NotoSerif-VariableFont_wdth,wght.ttf",
        "RobotoSerif-VariableFont_GRAD,opsz,wdth,wght.ttf",
        "DejaVuSerif-Bold.ttf",
        "DejaVuSerif.ttf",
    ],
}

_CJK_CANDIDATES: dict[str, list[str]] = {
    "sans": [
        "NotoSansCJK-Bold.ttc",
        "NotoSansCJK-Regular.ttc",
        "NotoSansJP-VariableFont_wght.ttf",
    ],
    "display": [
        "NotoSansCJK-Bold.ttc",
        "NotoSansCJK-Regular.ttc",
    ],
    "mono": [
        "NotoSansCJK-Regular.ttc",
        "NotoSansCJK-Bold.ttc",
    ],
    "serif": [
        "NotoSerifCJK-Bold.ttc",
        "NotoSerifCJK-Regular.ttc",
        "BIZUDPMincho-Regular.ttf",
    ],
}


@lru_cache(maxsize=1)
def _index_system_fonts() -> dict[str, str]:
    """Build a filename -> full path map of installed system fonts."""
    index: dict[str, str] = {}
    for base in _SEARCH_DIRS:
        if not base.exists():
            continue
        for ext in ("*.ttf", "*.otf", "*.ttc"):
            for p in base.rglob(ext):
                index.setdefault(p.name, str(p))
    return index


@lru_cache(maxsize=64)
def _fc_match(family: str, bold: bool = False) -> str | None:
    """Resolve a font family name via fontconfig if available."""
    if not shutil.which("fc-match"):
        return None
    query = f"{family}:weight=bold" if bold else family
    try:
        out = subprocess.check_output(
            ["fc-match", "-f", "%{file}", query],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2.0,
        ).strip()
        if out and Path(out).exists():
            return out
    except Exception:
        return None
    return None


def resolve_font_path(
    role: str = "sans",
    cjk: bool = False,
    family: str | None = None,
    weight: int = 600,
) -> str | None:
    """Find the best available font file path for the requested role/script."""
    if family:
        p = Path(family)
        if p.exists():
            return str(p)
        matched = _fc_match(family, bold=weight >= 600)
        if matched:
            return matched

    index = _index_system_fonts()
    table = _CJK_CANDIDATES if cjk else _LATIN_CANDIDATES
    candidates = table.get(role, table["sans"])

    # Prefer Regular over Bold when light/regular weight is requested for static fonts
    if weight < 550 and role == "mono":
        candidates = [
            "IBMPlexMono-Regular.ttf",
            "IBMPlexMono-SemiBold.ttf",
            "IBMPlexMono-Bold.ttf",
            "DejaVuSansMono.ttf",
        ]
    elif weight < 550 and cjk and role == "sans":
        candidates = ["NotoSansCJK-Regular.ttc", "NotoSansCJK-Bold.ttc"]

    for name in candidates:
        if name in index:
            return index[name]

    # Fallback via fontconfig generic families
    generic = "Noto Sans CJK JP" if cjk else {"mono": "monospace", "serif": "serif"}.get(role, "sans-serif")
    matched = _fc_match(generic, bold=weight >= 600)
    if matched:
        return matched

    # Last resort: any ttf/otf/ttc we indexed
    for path in index.values():
        return path
    return None


@lru_cache(maxsize=256)
def load_font(
    size: int,
    role: str = "sans",
    weight: int = 600,
    cjk: bool = False,
    family: str | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a FreeType font with optional variable-font weight axis setting."""
    px = max(8, int(round(size)))
    path = resolve_font_path(role=role, cjk=cjk, family=family, weight=weight)
    if not path:
        return ImageFont.load_default()

    # For Noto CJK .ttc collections, index 0 is JP/SC/TC compatible; index 0 works cleanly
    font = ImageFont.truetype(path, size=px, index=0)

    # Apply variable font weight axis if supported by the font
    try:
        axes = font.get_variation_axes()
        if axes:
            vals: list[float] = []
            for ax in axes:
                tag = ax.get("name", b"")
                tag_str = tag.decode("utf-8", errors="ignore") if isinstance(tag, bytes) else str(tag)
                lo = float(ax.get("minimum", 100))
                hi = float(ax.get("maximum", 900))
                default = float(ax.get("default", 400))
                if tag_str.lower() in {"weight", "wght"}:
                    vals.append(max(lo, min(hi, float(weight))))
                elif tag_str.lower() in {"optical size", "opsz"}:
                    vals.append(max(lo, min(hi, float(px))))
                else:
                    vals.append(default)
            font.set_variation_by_axes(vals)
    except Exception:
        pass

    return font


def pick_font_for_text(
    text: str,
    size: int,
    role: str = "sans",
    weight: int = 600,
    family: str | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Select CJK or Latin font automatically based on the text content."""
    return load_font(size=size, role=role, weight=weight, cjk=has_cjk(text), family=family)
