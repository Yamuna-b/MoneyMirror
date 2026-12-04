"""Pydantic request/response models (API layer only)."""
from __future__ import annotations

from typing import Any, List

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_name: str
    user_email: str


class ProfileIn(BaseModel):
    income: float = 0
    other_income: float = 0
    savings: float = 0
    min_balance: float = 0
    rent: float = 0
    utilities: float = 0
    insurance: float = 0
    subscriptions: float = 0
    food: float = 0
    transport: float = 0
    dining: float = 0
    shopping: float = 0
    misc: float = 0
    emis: List[Any] = Field(default_factory=list)
    horizon_months: int = 0
    safety_target: float = 0


class ScenarioIn(BaseModel):
    name: str
    scenario_type: str
    params: dict = Field(default_factory=dict)


class GoalIn(BaseModel):
    name: str
    target_amount: float
    target_months: int
    category: str = "other"


class GoalOut(BaseModel):
    id: int
    user_id: int
    name: str
    target_amount: float
    target_months: int
    category: str
    is_active: bool
    created_at: Any

    model_config = ConfigDict(from_attributes=True)


class SimulateRequest(BaseModel):
    scenario_ids: List[int] = Field(default_factory=list)
    simulation_mode: str = "moderate"
    combine_scenarios: bool = False


class ScenarioParseRequest(BaseModel):
    text: str = Field(min_length=4, max_length=400)


class DecisionAnalyzeRequest(BaseModel):
    horizon_months: int = Field(default=12, ge=1, le=60)
    extra_monthly_cut: float = Field(default=2000, ge=0)
    goal_target_amount: float = Field(default=50000, gt=0)
    goal_target_months: int = Field(default=6, ge=1, le=60)
    proposed_rent: float = Field(default=0, ge=0)


class ExplainRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=3, ge=1, le=5)
