"""Initial MoneyMirror schema with pgvector support.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

try:
    from pgvector.sqlalchemy import Vector
except ImportError:  # pragma: no cover
    Vector = None

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _embedding_column_type():
    bind = op.get_bind()
    if bind is not None and bind.dialect.name == "postgresql" and Vector is not None:
        return Vector(64)
    return sa.JSON()


def upgrade() -> None:
    bind = op.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("hashed_pw", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_id", "users", ["id"], unique=False)

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=True),
        sa.Column("embedding", _embedding_column_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_knowledge_chunks_id", "knowledge_chunks", ["id"], unique=False)
    op.create_index("ix_knowledge_chunks_slug", "knowledge_chunks", ["slug"], unique=True)

    op.create_table(
        "financial_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("income", sa.Float(), nullable=True),
        sa.Column("other_income", sa.Float(), nullable=True),
        sa.Column("savings", sa.Float(), nullable=True),
        sa.Column("min_balance", sa.Float(), nullable=True),
        sa.Column("rent", sa.Float(), nullable=True),
        sa.Column("utilities", sa.Float(), nullable=True),
        sa.Column("insurance", sa.Float(), nullable=True),
        sa.Column("subscriptions", sa.Float(), nullable=True),
        sa.Column("food", sa.Float(), nullable=True),
        sa.Column("transport", sa.Float(), nullable=True),
        sa.Column("dining", sa.Float(), nullable=True),
        sa.Column("shopping", sa.Float(), nullable=True),
        sa.Column("misc", sa.Float(), nullable=True),
        sa.Column("emis", sa.JSON(), nullable=True),
        sa.Column("horizon_months", sa.Integer(), nullable=True),
        sa.Column("safety_target", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_financial_profiles_id", "financial_profiles", ["id"], unique=False)
    op.create_index("ix_profiles_user_id", "financial_profiles", ["user_id"], unique=False)

    op.create_table(
        "scenarios",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("scenario_type", sa.String(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scenarios_id", "scenarios", ["id"], unique=False)
    op.create_index("ix_scenarios_user_active", "scenarios", ["user_id", "is_active"], unique=False)

    op.create_table(
        "goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("target_amount", sa.Float(), nullable=False),
        sa.Column("target_months", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_goals_id", "goals", ["id"], unique=False)
    op.create_index("ix_goals_user_active", "goals", ["user_id", "is_active"], unique=False)

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("profile_snapshot", sa.JSON(), nullable=True),
        sa.Column("scenario_ids", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sim_runs_user_created", "simulation_runs", ["user_id", "created_at"], unique=False)
    op.create_index("ix_simulation_runs_id", "simulation_runs", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_simulation_runs_id", table_name="simulation_runs")
    op.drop_index("ix_sim_runs_user_created", table_name="simulation_runs")
    op.drop_table("simulation_runs")

    op.drop_index("ix_goals_user_active", table_name="goals")
    op.drop_index("ix_goals_id", table_name="goals")
    op.drop_table("goals")

    op.drop_index("ix_scenarios_user_active", table_name="scenarios")
    op.drop_index("ix_scenarios_id", table_name="scenarios")
    op.drop_table("scenarios")

    op.drop_index("ix_profiles_user_id", table_name="financial_profiles")
    op.drop_index("ix_financial_profiles_id", table_name="financial_profiles")
    op.drop_table("financial_profiles")

    op.drop_index("ix_knowledge_chunks_slug", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_id", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_id", table_name="users")
    op.drop_table("users")
