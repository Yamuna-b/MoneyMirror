"""SQLAlchemy models and session factory."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
import logging

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

from config import get_settings

try:
    from pgvector.sqlalchemy import Vector  # type: ignore
    HAS_PGVECTOR = True
except ImportError:  # pragma: no cover - optional when running SQLite-only locally
    Vector = None
    HAS_PGVECTOR = False

EMBEDDING_DIM = 64

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SQLITE_PATH = BASE_DIR / "money_mirror.db"

_settings = get_settings()

DATABASE_URL = os.getenv("MM_DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH}")

def _is_sqlite_url(url: str) -> bool:
    return url.strip().lower().startswith("sqlite")


def _make_engine(database_url: str):
    if _is_sqlite_url(database_url):
        file_path = Path(database_url.removeprefix("sqlite:///"))
        file_path.parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}
    else:
        connect_args = {}
    return create_engine(database_url, connect_args=connect_args, pool_pre_ping=not _is_sqlite_url(database_url))


def _fallback_to_sqlite() -> None:
    global engine, SessionLocal, _is_sqlite, DATABASE_URL
    DATABASE_URL = f"sqlite:///{DEFAULT_SQLITE_PATH}"
    engine = _make_engine(DATABASE_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    _is_sqlite = True
    logger.info("Falling back to local SQLite database at %s", DEFAULT_SQLITE_PATH)


_is_sqlite = _is_sqlite_url(DATABASE_URL)
engine = _make_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def init_db() -> None:
    cfg = get_settings()
    try:
        if not _is_sqlite and HAS_PGVECTOR:
            try:
                with engine.begin() as conn:
                    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except SQLAlchemyError as ext_exc:
                logger.warning("Could not enable pgvector extension automatically: %s", ext_exc)
        Base.metadata.create_all(bind=engine)
    except SQLAlchemyError as exc:
        if not _is_sqlite and not cfg.is_production:
            logger.warning("Primary DB unreachable in %s, falling back to local SQLite.", cfg.environment, exc_info=True)
            _fallback_to_sqlite()
            Base.metadata.create_all(bind=engine)
        else:
            logger.error("Database initialization failed in %s mode: %s", cfg.environment, exc, exc_info=True)
            raise


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    hashed_pw = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    profiles = relationship("FinancialProfile", back_populates="user", cascade="all, delete")
    scenarios = relationship("Scenario", back_populates="user", cascade="all, delete")
    simulations = relationship("SimulationRun", back_populates="user", cascade="all, delete")
    goals = relationship("Goal", back_populates="user", cascade="all, delete")


class FinancialProfile(Base):
    __tablename__ = "financial_profiles"
    __table_args__ = (Index("ix_profiles_user_id", "user_id"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    income = Column(Float, default=0)
    other_income = Column(Float, default=0)
    savings = Column(Float, default=0)
    min_balance = Column(Float, default=_settings.default_min_balance)
    rent = Column(Float, default=0)
    utilities = Column(Float, default=0)
    insurance = Column(Float, default=0)
    subscriptions = Column(Float, default=0)
    food = Column(Float, default=0)
    transport = Column(Float, default=0)
    dining = Column(Float, default=0)
    shopping = Column(Float, default=0)
    misc = Column(Float, default=0)
    emis = Column(JSON, default=list)
    horizon_months = Column(Integer, default=_settings.default_horizon_months)
    safety_target = Column(Float, default=_settings.safety_target_months)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user = relationship("User", back_populates="profiles")


class Scenario(Base):
    __tablename__ = "scenarios"
    __table_args__ = (Index("ix_scenarios_user_active", "user_id", "is_active"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    scenario_type = Column(String, nullable=False)
    params = Column(JSON, default=dict)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="scenarios")


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (Index("ix_goals_user_active", "user_id", "is_active"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    target_amount = Column(Float, nullable=False)
    target_months = Column(Integer, nullable=False)
    category = Column(String, nullable=False, default="other")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="goals")


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (Index("ix_sim_runs_user_created", "user_id", "created_at"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    profile_snapshot = Column(JSON)
    scenario_ids = Column(JSON)
    result = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="simulations")


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String, unique=True, index=True, nullable=False)
    title = Column(String, nullable=False)
    category = Column(String, nullable=False)
    content = Column(String, nullable=False)
    tags = Column(JSON, default=list)
    embedding = Column(
        Vector(EMBEDDING_DIM) if (not _is_sqlite and HAS_PGVECTOR and Vector is not None) else JSON,
        nullable=False,
    )
    created_at = Column(DateTime, default=datetime.utcnow)
