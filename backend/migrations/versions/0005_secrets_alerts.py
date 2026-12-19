"""Secret templates and alerting."""
import sqlalchemy as sa
from alembic import op

revision = "0005_secrets_alerts"
down_revision = "0004_projects"
branch_labels = None
depends_on = None

def upgrade():
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "secret_templates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("content_encrypted", sa.Text, nullable=False),
        sa.Column("updated_at", timestamp, nullable=False),
    )
    op.create_table(
        "alert_channels",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("config_encrypted", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
    )
    op.create_table(
        "alert_rules",
        sa.Column("metric", sa.String(8), primary_key=True),
        sa.Column("threshold", sa.Integer, nullable=False),
        sa.Column("minutes", sa.Integer, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
    )
    op.create_table(
        "alert_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("metric", sa.String(8), nullable=False),
        sa.Column("value", sa.Integer, nullable=False),
        sa.Column("threshold", sa.Integer, nullable=False),
        sa.Column("delivered", sa.Integer, nullable=False),
        sa.Column("failed", sa.Integer, nullable=False),
        sa.Column("at", timestamp, nullable=False),
    )

def downgrade():
    for table in ("alert_events", "alert_rules", "alert_channels", "secret_templates"):
        op.drop_table(table)
