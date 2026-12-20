"""Write frontend/panel-layout.json: where the display draws each element, for the editor's preview.

Read from the decompiled HMI projects (HMI/**/n2t-out-visual), so the preview follows the firmware.
Run again after a change of the HMI pages:  python scripts/make_panel_layout.py
"""
from __future__ import annotations

import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "custom_components" / "nspanel_lovelace_ui" / "frontend" / "panel-layout.json"
SOURCES = {"eu": "HMI", "us-l": "HMI/US/landscape", "us-p": "HMI/US/portrait"}
PAGES = ("cardGrid", "cardGrid2", "cardEntities", "cardQR", "screensaver", "screensaver2", "screensaver3")
# Heights of the display fonts by index (HMI/BUILD.md, step 4); us-p has no "corners" font 7.
FONTS = {"eu": [24, 32, 32, 48, 80, 128, 16, 15, 64], "us-p": [24, 32, 32, 48, 80, 128, 16, 64]}
FONTS["us-l"] = FONTS["eu"]
SIZE = {"eu": [480, 320], "us-l": [480, 320], "us-p": [320, 480]}
# Not part of the normal picture: helpers, notifications, page wide hotspots, pictures of firmware 55.
SKIP = re.compile(r"^(tId|tTmp|tSend|tInstruction|tNotify\w+|p0|pMain|pF\d|mSwipe\w+|mSpecial|tc0|m0|m1|m2|m3)$")
_COMPONENT = re.compile(r"^(Text|Button|Dual-state Button|Slider|Number|Hotspot|Picture) (\w+)$")
_ATTRIBUTE = re.compile(r"^        ([A-Za-z][\w. ]*?) *: (.*)$")


def page(path: Path, name: str) -> dict[str, list]:
    """element -> [x, y, width, height, font index or null, "l" | "c" | "r"]"""
    elements: dict[str, dict[str, str]] = {}
    current = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line and not line[0].isspace():
            match = _COMPONENT.match(line)
            current = elements.setdefault(match.group(2), {}) if match else None
        elif current is not None and (match := _ATTRIBUTE.match(line)):
            current.setdefault(match.group(1), match.group(2).strip())
    result = {}
    for key, values in elements.items():
        qr_area = name == "cardQR" and key in ("m0", "m1")
        if "x coordinate" not in values or (SKIP.match(key) and not qr_area):
            continue
        box = [int(values[k]) for k in ("x coordinate", "y coordinate", "Width", "Height")]
        font = int(values["Font ID"]) if values.get("Font ID", "").isdigit() else None
        result[key] = [*box, font, values.get("Horizontal Alignment", "center")[0]]
    return dict(sorted(result.items()))


def build() -> dict:
    return {model: {"size": SIZE[model], "fonts": FONTS[model],
                    "pages": {name: page(ROOT / folder / "n2t-out-visual" / f"{name}.txt", name) for name in PAGES}}
            for model, folder in SOURCES.items()}


def text() -> str:
    """One element per line, so a changed page gives a readable diff."""
    raw = json.dumps(build(), indent=1)
    return re.sub(r"\[\s+([^\[\]]*?)\s+\]", lambda m: "[" + re.sub(r"\s+", " ", m.group(1)) + "]", raw) + "\n"


if __name__ == "__main__":
    TARGET.write_text(text(), encoding="utf-8", newline="\n")
