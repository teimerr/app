import re
from pathlib import Path

from teimerr.settings import Settings

CONFIGURATION_DOC = Path(__file__).parents[3] / "docs" / "configuration.md"


def test_every_setting_is_documented() -> None:
    documented = set(re.findall(r"^\| `([A-Z_]+)` \|", CONFIGURATION_DOC.read_text(), re.MULTILINE))
    settings = {name.upper() for name in Settings.model_fields}

    assert documented == settings, (
        f"docs/configuration.md is out of step with teimerr.settings.Settings: "
        f"undocumented {sorted(settings - documented)}, stale {sorted(documented - settings)}"
    )
