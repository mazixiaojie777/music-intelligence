"""Store explicit candidate metadata permission."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tracks", sa.Column("external_ai_permission", sa.Boolean(),
                                     server_default=sa.false(), nullable=False))


def downgrade():
    op.drop_column("tracks", "external_ai_permission")
