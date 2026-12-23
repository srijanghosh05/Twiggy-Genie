"""Genie conversations and their messages. Every query filters on the caller's user_id."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.models import Conversation, Message, User

ROLES = ("user", "model", "tool")


def _own(db: Session, user: User, conversation_id: str) -> Conversation:
    conv = db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id))
    if conv is None:  # same error for "someone else's" and "doesn't exist"
        raise DomainError("NOT_FOUND", f"No conversation with id {conversation_id!r}")
    return conv


def create_conversation(db: Session, user: User) -> dict:
    conv = Conversation(user_id=user.id)
    db.add(conv)
    db.commit()
    return {"id": conv.id}


def ensure_conversation(db: Session, user: User, conversation_id: str) -> None:
    _own(db, user, conversation_id)


def add_message(db: Session, user: User, conversation_id: str, role: str, content: dict) -> int:
    if role not in ROLES:
        raise ValueError(f"bad role {role!r}")
    _own(db, user, conversation_id)
    msg = Message(conversation_id=conversation_id, role=role, content=content)
    db.add(msg)
    db.commit()
    return msg.id


def history(db: Session, user: User, conversation_id: str) -> list[dict]:
    """[{role, content}] in order: what the agent replays and the gate reads."""
    _own(db, user, conversation_id)
    rows = db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                      .order_by(Message.id)).all()
    return [{"role": m.role, "content": m.content} for m in rows]


def _text_of(role: str, content: dict) -> str | None:
    if role == "user":
        return content.get("text")
    if role == "model":
        return "".join(p.get("text", "") for p in content.get("parts", [])
                       if p.get("text") and not p.get("thought")) or None
    return None


def conversation_out(db: Session, user: User, conversation_id: str) -> dict:
    conv = _own(db, user, conversation_id)
    rows = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    return {
        "id": conv.id,
        "created_at": conv.created_at.isoformat(),
        "messages": [{"id": m.id, "role": m.role, "text": _text_of(m.role, m.content),
                      "content": m.content, "created_at": m.created_at.isoformat()} for m in rows],
    }
