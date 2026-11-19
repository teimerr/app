"""The server's error page looks like the app: same font, same colors (decision 0022).

The web app's side is checked by apps/app/e2e/theme.spec.ts, which reads what
the browser renders, and by ESLint, which keeps color and font literals out of
app code.
"""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

import teimerr.web
from teimerr.web.theme import THEME

REPO = Path(__file__).parents[4]
APP_THEME = REPO / "packages" / "core" / "src" / "theme.json"
SERVER_THEME = Path(teimerr.web.__file__).parent / "theme.json"
TEMPLATES = Path(teimerr.web.__file__).parent / "templates"

_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(", re.IGNORECASE)
_FONT = re.compile(r"font-family\s*:|font\s*:", re.IGNORECASE)


def test_the_server_ships_the_apps_theme() -> None:
    assert json.loads(SERVER_THEME.read_text()) == json.loads(APP_THEME.read_text()), (
        "apps/server/src/teimerr/web/theme.json differs from packages/core/src/theme.json, "
        "which the app uses. Run `pnpm theme:sync` to copy it."
    )


def test_the_error_page_takes_font_and_colors_from_the_theme(client: TestClient) -> None:
    page = client.get("/oauth/callback/google").text

    for scheme in ("light", "dark"):
        colors = THEME.colors[scheme]
        for value in (colors.background, colors.foreground, colors.muted_foreground):
            assert value in page, f"{scheme} {value} missing from the error page"
    assert f"font-family: {THEME.web_font_family};" in page
    assert set(_COLOR.findall(page)) <= {
        value for colors in THEME.colors.values() for value in colors.model_dump().values()
    }


def test_templates_set_no_colors_or_fonts_of_their_own() -> None:
    for template in TEMPLATES.glob("*.html"):
        source = template.read_text()

        assert not _COLOR.search(source), (
            f"{template.name} sets a color. Use the theme's variables (var(--foreground), "
            "var(--muted-foreground), var(--background)), which match the app."
        )
        assert not _FONT.search(source), (
            f"{template.name} sets a font. The theme sets it for the body, as in the app."
        )
