"""Developer project folders."""
import sqlalchemy as sa
from alembic import op

revision = "0003_file_grants"
down_revision = "0002_log_sources"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "file_grants",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(512), nullable=False),
        sa.UniqueConstraint("user_id", "path"),
    )
    op.create_index("ix_file_grants_user_id", "file_grants", ["user_id"])

def downgrade():
    op.drop_table("file_grants")
