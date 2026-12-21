# backend/app/ai/features/catch_up.py
"""CatchUpFeature: a short 'where are we with this client' summary (see app/ai/prompts/catch_up.py)."""

from pydantic import BaseModel, Field

from app.ai.base import BaseAIFeature
from app.ai.prompts.catch_up import build_catch_up_prompt


class CatchUpResult(BaseModel):
    summary: str = Field(..., max_length=1200)
    last_contact: str = Field(..., max_length=300)
    open_items: list[str] = Field(default_factory=list, max_length=6)
    next_step: str = Field(..., max_length=400)


class CatchUpFeature(BaseAIFeature[dict, CatchUpResult]):
    feature_name = "catch_up"
    response_schema = CatchUpResult

    def build_prompt(self, context: dict) -> str:  # type: ignore[override]
        return build_catch_up_prompt(context)
