"""Structured outputs the agents must return."""
from pydantic import BaseModel, Field


class Argument(BaseModel):
    claim: str = Field(description="The argument in one sentence")
    evidence: str = Field(description="Exact figures or facts from the dossier that support the claim")


class Thesis(BaseModel):
    conviction: int = Field(ge=1, le=10, description="Strength of the case given the evidence, 1-10")
    arguments: list[Argument] = Field(min_length=3, max_length=3, description="Exactly three, most important first")
    key_condition: str = Field(description="Adventurer: what must go right. Devil's advocate: what would break the bear case")