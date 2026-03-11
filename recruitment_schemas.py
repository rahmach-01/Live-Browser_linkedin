"""
Structured output schemas for the LinkedIn + CV recruitment analysis report.
"""
from typing import Optional
from pydantic import BaseModel, Field


class LinkFinding(BaseModel):
    """One finding from a link (e.g. LinkedIn) vs CV."""
    link_type: str = Field(description="e.g. LinkedIn, GitHub, Portfolio")
    url: str = Field(description="The link URL")
    confirms: Optional[str] = Field(None, description="What CV claim this supports")
    contradicts: Optional[str] = Field(None, description="What CV claim this weakens")
    extra_signal: Optional[str] = Field(None, description="Anything from link not mentioned in CV")


class HuntingSignal(BaseModel):
    """A signal that makes the candidate stand out."""
    signal: str = Field(description="e.g. Impact Pattern, Trajectory Velocity")
    evidence: str = Field(description="Specific evidence from CV or LinkedIn")
    strength: str = Field(description="strong | moderate | weak")
    why_it_matters: str = Field(description="What this predicts about the person")


class VerificationFlag(BaseModel):
    """Something to verify or ask in interview."""
    flag: str = Field(description="What needs to be confirmed")
    source: str = Field(description="Where the discrepancy came from")
    question_to_ask: str = Field(description="Exact question for hiring manager")
    blocking: bool = Field(description="Whether this is blocking for hire")


class CandidateReport(BaseModel):
    """Full recruitment analysis report."""
    link_findings: list[LinkFinding] = Field(default_factory=list)
    hunting_signals: list[HuntingSignal] = Field(default_factory=list)
    verification_flags: list[VerificationFlag] = Field(default_factory=list)
