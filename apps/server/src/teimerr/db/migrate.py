"""Schema migrations with Alembic. `teimerr migrate` runs `upgrade("head")`.

Migrations run as the login in DATABASE_URL, which owns the schema. They live
in the package (`teimerr/db/migrations/versions/`), so the image carries them.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL

SCRIPT_LOCATION = "teimerr.db:migrations"


def alembic_config(database_url: URL) -> Config:
    config = Config()
    config.set_main_option("script_location", SCRIPT_LOCATION)
    # env.py reads this; without it, it reads DATABASE_URL from the environment.
    config.attributes["database_url"] = database_url
    return config


def upgrade(database_url: URL, revision: str = "head") -> None:
    command.upgrade(alembic_config(database_url), revision)


def downgrade(database_url: URL, revision: str) -> None:
    command.downgrade(alembic_config(database_url), revision)
