"""POST /api/eval/token: the organiser's automated tests create a fresh user with a
given profile and get back a bearer token for /mcp. Contract: response is exactly
{"token": "..."} with status 200; each call creates a new user."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain import auth
from app.domain.eta import canonical_city
from app.domain.rules import DIETS, normalize_allergen, normalize_diet

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalTokenIn(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = Field(default=500, gt=0)

    @field_validator("diet")
    @classmethod
    def _diet(cls, v: str) -> str:
        v = normalize_diet(v)
        if v not in DIETS:
            raise ValueError(f"diet must be one of {', '.join(DIETS)} (got {v!r})")
        return v

    @field_validator("city")
    @classmethod
    def _city(cls, v: str) -> str:
        return canonical_city(v)  # ValueError for unsupported cities -> 422

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, v: list[str]) -> list[str]:
        # Normalise known aliases; keep unknown names (as normalised) instead of
        # rejecting, so the organiser's test never gets a 422 for an allergen list.
        return sorted({normalize_allergen(a) for a in v if a and a.strip()})


class EvalTokenOut(BaseModel):
    token: str


@router.post("/token", response_model=EvalTokenOut)
def eval_token(body: EvalTokenIn, db: Session = Depends(get_db)) -> EvalTokenOut:
    user = auth.create_eval_user(db, diet=body.diet, allergens=body.allergens,
                                 city=body.city, budget=body.budget)
    return EvalTokenOut(token=auth.issue_token(user))
