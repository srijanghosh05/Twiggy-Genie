"""Genie conversations and their messages. Every query filters on the caller's user_id."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.domain.orders import as_utc
from app.models import Conversation, Message, User

ROLES = ("user", "model", "tool", "context")
HIDDEN_ROLES = ("context",)  # the loop's own snapshots: sent to the model, never shown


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


TITLE_CHARS = 60


def list_conversations(db: Session, user: User, *, limit: int = 50) -> list[dict]:
    """The user's conversations, most recently active first. The title is the first
    user message; a conversation with no messages yet is titled "New chat"."""
    last = (select(Message.conversation_id, func.max(Message.created_at).label("at"))
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Conversation.user_id == user.id).group_by(Message.conversation_id).subquery())
    rows = db.execute(
        select(Conversation, last.c.at).outerjoin(last, last.c.conversation_id == Conversation.id)
        .where(Conversation.user_id == user.id)
        .order_by(func.coalesce(last.c.at, Conversation.created_at).desc(), Conversation.id.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    ids = [c.id for c, _ in rows]
    first_text: dict[str, str] = {}
    if ids:
        for m in db.scalars(select(Message).where(Message.conversation_id.in_(ids), Message.role == "user")
                            .order_by(Message.id)):
            first_text.setdefault(m.conversation_id, (m.content or {}).get("text", ""))
    out = []
    for conv, at in rows:
        title = " ".join(first_text.get(conv.id, "").split()) or "New chat"
        if len(title) > TITLE_CHARS:
            title = title[: TITLE_CHARS - 1].rstrip() + "…"
        out.append({"id": conv.id, "title": title, "created_at": as_utc(conv.created_at).isoformat(),
                    "updated_at": as_utc(at or conv.created_at).isoformat()})
    return out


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
        "created_at": as_utc(conv.created_at).isoformat(),
        "messages": [{"id": m.id, "role": m.role, "text": _text_of(m.role, m.content),
                      "content": m.content, "created_at": as_utc(m.created_at).isoformat()}
                     for m in rows if m.role not in HIDDEN_ROLES],
    }
