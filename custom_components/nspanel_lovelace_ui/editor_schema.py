"""Card editor side of the shared schema (the rules live in backend/config_schema.py)."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from .backend.config_schema import CARD_TYPES, CARDS, Issue, collect_issues, schema_json  # noqa: F401


class EditorError(Exception):
    """A websocket request cannot be answered (code is sent to the editor)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ConflictError(Exception):
    """The file changed on disk since the editor loaded it."""


@lru_cache(maxsize=1)
def icon_picker() -> dict:
    """Blocking: picker data for the editor (frontend/mdi-icons.json, made by update_mdi.py).

    Only icons the panel font has: [name, "alias alias", [tag indexes], (1 if deprecated)] rows
    and the MDI categories ("tags") they refer to.
    """
    return json.loads((Path(__file__).parent / "frontend" / "mdi-icons.json").read_text(encoding="utf-8"))


def _hex(rgb565: int) -> str:
    """The colour as the display shows it (RGB565)."""
    red, green, blue = rgb565 >> 11 & 31, rgb565 >> 5 & 63, rgb565 & 31
    return f"#{red << 3 | red >> 2:02x}{green << 2 | green >> 4:02x}{blue << 3 | blue >> 2:02x}"


def item_color(item: dict, get_state, render) -> str | None:
    """Icon colour of a card row for the preview (None: empty slot), chosen like HAEntity.render.

    get_state(entity_id) returns a State or None, render(template) the result or None. The colour
    rules themselves are the backend's (ha_colors.get_entity_color, weather.color).
    """
    from .backend import ha_colors, weather
    from .backend.libs.helper import rgb_dec565, template_of

    entity_id, status = item.get("entity"), item.get("status")
    if not isinstance(entity_id, str) or entity_id in ("", "delete"):
        return None
    status = status if isinstance(status, str) and status else None
    configured = item.get("color")
    template = template_of(configured)
    color = render(template[3:]) if template else configured
    domain = entity_id.split(".", 1)[0]
    if domain in ("navigate", "iText"):
        if domain == "navigate" and status and configured is None:
            return item_color({"entity": status}, get_state, render)
        if isinstance(color, dict):  # state -> colour, by the status entity
            state = get_state(status) if status else None
            color = color.get(state.state if state else "off", color.get("off"))
        return _hex(ha_colors.get_entity_color(domain, "off", {}, color) if color else rgb_dec565([68, 115, 158]))
    state = get_state(status or entity_id)
    if state is None and (domain != "service" or status):
        return _hex(6666)  # the panel shows "not found"
    value, attributes = (state.state, state.attributes) if state else ("", {})
    if domain == "service":
        domain = status.split(".", 1)[0] if status else "script"
    if domain == "weather" and color is None:
        sun = get_state("sun.sun")
        return _hex(weather.color(value, weather.sun_is_down({"state": sun.state} if sun else None)))
    return _hex(ha_colors.get_entity_color(domain, value, attributes, color))


def default_icon(entity_id: str, state) -> str | None:
    """MDI name the panel shows for an entity row without an icon (None: no icon, e.g. delete).

    The same rules the cards use (backend/ha_icons.py): domain, state, device_class.
    """
    from .backend import ha_icons

    if not entity_id or entity_id == "delete":
        return None
    if entity_id.startswith(("navigate.", "iText.")):
        return "gesture-tap-button"
    if entity_id.startswith("service."):
        return ha_icons.default_icon_name("script", None)  # like a script unless a status entity is set
    if state is None:
        return None  # the panel shows "not found"
    domain = entity_id.split(".", 1)[0]
    attributes = state.attributes
    return ha_icons.default_icon_name(domain, state.state, attributes.get("device_class"),
                                      attributes.get("media_content_type"))
