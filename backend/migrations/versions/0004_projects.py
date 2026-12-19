"""Git projects and their deployments."""
import sqlalchemy as sa
from alembic import op

revision = "0004_projects"
down_revision = "0003_file_grants"
branch_labels = None
depends_on = None

def upgrade():
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("repo_url", sa.String(300), nullable=False),
        sa.Column("path", sa.String(512), nullable=False, unique=True),
        sa.Column("branch", sa.String(100), nullable=False),
        sa.Column("auth", sa.String(8), nullable=False),
        sa.Column("token_encrypted", sa.Text),
        sa.Column("private_key_encrypted", sa.Text),
        sa.Column("public_key", sa.Text),
        sa.Column("hook", sa.Text, nullable=False),
        sa.Column("pm2_name", sa.String(64), nullable=False),
        sa.Column("ecosystem_encrypted", sa.Text),
        sa.Column("webhook_slug", sa.String(32), nullable=False, unique=True),
        sa.Column("webhook_secret_encrypted", sa.Text, nullable=False),
        sa.Column("webhook_enabled", sa.Boolean, nullable=False),
        sa.Column("redeploy_requested", sa.Boolean, nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
    )
    op.create_table(
        "deployments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("triggered_by", sa.String(64), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("exit_code", sa.Integer),
        sa.Column("commit_before", sa.String(16)),
        sa.Column("commit_after", sa.String(16)),
        sa.Column("log", sa.Text, nullable=False),
        sa.Column("started_at", timestamp, nullable=False),
        sa.Column("finished_at", timestamp),
    )
    op.create_index("ix_deployments_project_id", "deployments", ["project_id"])
    op.create_index("deployments_one_running", "deployments", ["project_id"], unique=True,
                    postgresql_where=sa.text("status = 'running'"))

def downgrade():
    op.drop_table("deployments")
    op.drop_table("projects")
