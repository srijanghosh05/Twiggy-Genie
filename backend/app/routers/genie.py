"""Genie agent API. Same JWT bearer auth as the REST API.

POST /api/genie/conversations                 -> {id}
GET  /api/genie/conversations/{id}            -> {id, created_at, messages}
POST /api/genie/conversations/{id}/messages   -> text/event-stream of typed events
"""
import json

import anyio

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.agent.loop import LLMStream, run_turn
from app.db import get_db
from app.deps import current_token, get_current_user
from app.domain import conversations
from app.llm import gemini
from app.models import User

router = APIRouter(prefix="/api/genie", tags=["genie"])


def get_llm() -> LLMStream:
    """The model stream. Tests override this dependency with a scripted model."""
    return gemini.stream


class MessageIn(BaseModel):
    text: str = Field(max_length=2000)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text can't be empty")
        return v


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/conversations")
def create_conversation(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return conversations.create_conversation(db, user)


@router.get("/conversations")
def list_conversations(limit: int = 50, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)) -> list[dict]:
    return conversations.list_conversations(db, user, limit=limit)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)) -> dict:
    return conversations.conversation_out(db, user, conversation_id)


@router.post("/conversations/{conversation_id}/messages")
async def post_message(
    conversation_id: str, body: MessageIn, request: Request,
    user: User = Depends(get_current_user), token: str = Depends(current_token),
    db: Session = Depends(get_db), llm: LLMStream = Depends(get_llm),
) -> StreamingResponse:
    # Ownership is checked before streaming starts, so another user's id is a plain 404.
    await run_in_threadpool(conversations.ensure_conversation, db, user, conversation_id)
    user_id = user.id

    async def events():
        turn = run_turn(app=request.app, user_id=user_id, token=token,
                        conversation_id=conversation_id, text=body.text, llm=llm)
        try:
            async for event, data in turn:
                yield _sse(event, data)
        finally:
            # On a client disconnect, close the turn explicitly (and shielded) so it can
            # store results for unfinished tool calls; see run_turn.
            with anyio.CancelScope(shield=True):
                await turn.aclose()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
