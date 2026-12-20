"""Let profiles.role be 'doctor'.

0001 created `profiles_role_check` with only ('user', 'reviewer'); 0003 added the doctor feature and assumed no schema change was needed, so on
Postgres giving someone the doctor role was refused by that check. SQLite builds its tables from the models (no such check), so tests never saw it.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE profiles DROP CONSTRAINT IF EXISTS profiles_role_check")
    op.execute("ALTER TABLE profiles ADD CONSTRAINT profiles_role_check CHECK (role in ('user', 'reviewer', 'doctor'))")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("UPDATE profiles SET role = 'user' WHERE role = 'doctor'")
    op.execute("ALTER TABLE profiles DROP CONSTRAINT IF EXISTS profiles_role_check")
    op.execute("ALTER TABLE profiles ADD CONSTRAINT profiles_role_check CHECK (role in ('user', 'reviewer'))")
