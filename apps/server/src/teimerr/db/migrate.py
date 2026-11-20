"""Schema migrations with Alembic. `teimerr migrate` runs `upgrade("head")`.

Migrations run as the login in DATABASE_URL, which owns the schema. They live
in the package (`teimerr/db/migrations/versions/`), so the image carries them.
"""

from alembic import command
from alembic.config import Config
from alembic.script.revision import ResolutionError
from alembic.util import CommandError
from sqlalchemy.engine import URL

SCRIPT_LOCATION = "teimerr.db:migrations"


class UnknownRevisionError(Exception):
    """The database is at a revision this code doesn't have (decision 0034).

    A newer release migrated it, or a branch with a migration this code lacks.
    Going back to older code isn't supported: it may not work with the schema.
    """

    def __init__(self, revision: str) -> None:
        super().__init__(f"the database is at revision {revision}, which this code doesn't have")
        self.revision = revision


def alembic_config(database_url: URL) -> Config:
    config = Config()
    config.set_main_option("script_location", SCRIPT_LOCATION)
    # env.py reads this; without it, it reads DATABASE_URL from the environment.
    config.attributes["database_url"] = database_url
    return config


def upgrade(database_url: URL, revision: str = "head") -> None:
    try:
        command.upgrade(alembic_config(database_url), revision)
    except CommandError as error:
        # Alembic can't place the database's revision among this code's.
        if isinstance(error.__cause__, ResolutionError) and error.__cause__.argument != revision:
            raise UnknownRevisionError(error.__cause__.argument) from error
        raise


def downgrade(database_url: URL, revision: str) -> None:
    command.downgrade(alembic_config(database_url), revision)
