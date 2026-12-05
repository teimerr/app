"""The font and colors of the server's error page, which are the app's (decision 0022).

packages/core/src/theme.json sets them for the app. theme.json next to this
module is a copy the server ships (`pnpm theme:sync`), and test_theme keeps
the two equal. Values are checked as the module loads, so the CSS built from
them can hold nothing but colors and a list of font names.
"""

from importlib.resources import files
from typing import Annotated, Literal

from markupsafe import Markup
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

_HEX_COLOR = r"^#[0-9a-f]{6}$"
_FONT_LIST = r"^[A-Za-z0-9 ,-]+$"


_Hex = Annotated[str, Field(pattern=_HEX_COLOR)]


class Colors(BaseModel):
    """Every color of one scheme, including the ones used by the error page."""

    model_config = ConfigDict(extra="forbid", frozen=True, alias_generator=to_camel)

    background: _Hex
    foreground: _Hex
    card: _Hex
    card_foreground: _Hex
    popover: _Hex
    popover_foreground: _Hex
    primary: _Hex
    primary_foreground: _Hex
    secondary: _Hex
    secondary_foreground: _Hex
    muted: _Hex
    muted_foreground: _Hex
    accent: _Hex
    accent_foreground: _Hex
    destructive: _Hex
    destructive_foreground: _Hex
    destructive_container: _Hex
    destructive_container_foreground: _Hex
    border: _Hex
    input: _Hex
    ring: _Hex
    scrim: _Hex

    def css_variables(self) -> str:
        return (
            f" --background: {self.background}; --foreground: {self.foreground};"
            f" --muted-foreground: {self.muted_foreground};"
            f" --card: {self.card}; --border: {self.border}; --input: {self.input};"
            f" --primary: {self.primary}; --primary-foreground: {self.primary_foreground};"
            f" --accent: {self.accent};"
            f" --destructive: {self.destructive};"
            f" --destructive-container: {self.destructive_container};"
            f" --destructive-container-foreground: {self.destructive_container_foreground};"
        )


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    web_font_family: str = Field(alias="webFontFamily", pattern=_FONT_LIST)
    colors: dict[Literal["light", "dark"], Colors]

    def css(self) -> Markup:
        """CSS custom properties for both color schemes, and the body's font."""
        light, dark = self.colors["light"], self.colors["dark"]
        # Safe to mark: every value matched _HEX_COLOR or _FONT_LIST when the theme loaded.
        return Markup(  # noqa: S704
            f":root {{ color-scheme: light dark;{light.css_variables()} }}\n"
            f"@media (prefers-color-scheme: dark) {{ :root {{{dark.css_variables()} }} }}\n"
            f"body {{ font-family: {self.web_font_family}; }}"
        )


THEME = Theme.model_validate_json(files("teimerr.web").joinpath("theme.json").read_text())
