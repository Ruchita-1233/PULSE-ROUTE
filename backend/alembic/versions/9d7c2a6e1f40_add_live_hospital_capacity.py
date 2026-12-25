"""add live hospital emergency capacity and staff association"""
from alembic import op
import sqlalchemy as sa

revision = "9d7c2a6e1f40"
down_revision = "b31211c7cda6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("hospitals", sa.Column("accepts_emergencies", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("hospitals", sa.Column("available_doctors_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("hospitals", sa.Column("emergency_beds_available", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("hospitals", sa.Column("status_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("hospital_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_users_hospital_id_hospitals", "users", "hospitals", ["hospital_id"], ["id"])


def downgrade():
    op.drop_constraint("fk_users_hospital_id_hospitals", "users", type_="foreignkey")
    op.drop_column("users", "hospital_id")
    op.drop_column("hospitals", "status_updated_at")
    op.drop_column("hospitals", "emergency_beds_available")
    op.drop_column("hospitals", "available_doctors_count")
    op.drop_column("hospitals", "accepts_emergencies")
