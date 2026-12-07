"""Track MusicBrainz genre lookup results and provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tracks", sa.Column("genre_lookup", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("tracks", "genre_lookup")
