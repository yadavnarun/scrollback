"""${message}

Write idempotent SQL (IF NOT EXISTS / IF EXISTS, guarded DO blocks): a migration must be safe to run on any install,
however it got to the previous revision. Never edit a migration once it's released; add a new one. See
CONTRIBUTING.md ("Database migrations").

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    # Migrations are forward-only (docs/upgrading.md). Undo the upgrade here when that's lossless; otherwise raise.
    ${downgrades if downgrades else 'raise NotImplementedError("irreversible; restore a backup (docs/upgrading.md)")'}
