"""The font and colors of the server's error page, which are the app's (decision 0022).

packages/core/src/theme.json sets them for the app. theme.json next to this
module is a copy the server ships (`pnpm theme:sync`), and test_theme keeps
the two equal. Values are checked as the module loads, so the CSS built from
them can hold nothing but colors and a list of font names.
"""

from importlib.resources import files
from typing import Literal

from markupsafe import Markup
from pydantic import BaseModel, ConfigDict, Field

_HEX_COLOR = r"^#[0-9a-f]{6}$"
_FONT_LIST = r"^[A-Za-z0-9 ,-]+$"


class Colors(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    background: str = Field(pattern=_HEX_COLOR)
    text: str = Field(pattern=_HEX_COLOR)
    muted: str = Field(pattern=_HEX_COLOR)


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    web_font_family: str = Field(alias="webFontFamily", pattern=_FONT_LIST)
    colors: dict[Literal["light", "dark"], Colors]

    def css(self) -> Markup:
        """CSS custom properties for both color schemes, and the body's font."""
        light, dark = self.colors["light"], self.colors["dark"]
        # Safe to mark: every value matched _HEX_COLOR or _FONT_LIST when the theme loaded.
        return Markup(  # noqa: S704
            ":root { color-scheme: light dark;"
            f" --background: {light.background}; --text: {light.text}; --muted: {light.muted}; }}\n"
            "@media (prefers-color-scheme: dark) { :root {"
            f" --background: {dark.background}; --text: {dark.text}; --muted: {dark.muted}; }} }}\n"
            f"body {{ font-family: {self.web_font_family}; }}"
        )


THEME = Theme.model_validate_json(files("teimerr.web").joinpath("theme.json").read_text())
