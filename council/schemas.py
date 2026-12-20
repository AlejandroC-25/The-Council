"""Structured outputs the agents must return."""

from typing import Literal

from pydantic import BaseModel, Field


class Argument(BaseModel):
    claim: str = Field(description="The argument in one sentence")
    evidence: str = Field(description="Exact figures or facts from the dossier that support the claim")


class Thesis(BaseModel):
    conviction: int = Field(ge=1, le=10, description="Strength of the case given the evidence, 1-10")
    arguments: list[Argument] = Field(min_length=3, max_length=3, description="Exactly three, most important first")
    key_condition: str = Field(description="Adventurer: what must go right. Devil's advocate: what would break the bear case")


class DimensionScore(BaseModel):
    # Field order matters: the model writes reason first, then decides winner and score
    reason: str = Field(description="One sentence citing dossier figures")
    winner: Literal["adventurer", "devils_advocate", "tie"]
    score: int = Field(ge=0, le=10, description="How attractive the company is on this dimension, 0-10")


class JudgeReport(BaseModel):
    unsupported_claims: list[str] = Field(description="Short description of each claim without dossier support, prefixed with the agent")
    growth: DimensionScore
    profitability: DimensionScore
    financial_health: DimensionScore
    valuation: DimensionScore
    risks_and_catalysts: DimensionScore
    deciding_point: str = Field(description="The single factor that matters most for the verdict")
    what_would_change: str = Field(description="Observable development that would move the scores most")