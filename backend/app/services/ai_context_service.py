"""What the tutor may see and do (Level 2 part G; INC-008).

The "model" here is a deliberately gullible mock: it obeys any line of the
form `TOOL: name(argument)` that appears in the student's message OR in a
retrieved document — exactly what a real model does after a successful
prompt injection. Security therefore does not rely on the model:

1. Context is built on the server from the signed-in student's own data
   only: their last few conversations and the lessons of their current
   class. The request cannot name another student or add context.
2. Retrieved lesson text is untrusted DATA. It is passed in, quoted, never
   treated as instructions by the server.
3. Every tool call the model asks for is executed through the normal
   permission check (`can`) with the STUDENT's permissions, so an injected
   request for another learner's conversation is refused and recorded as an
   `ai_tool_denied` security event (not as the child's own access denial).
4. Minimal context: ids, titles, lesson text and the student's own messages;
   no emails, age bands, scores of others or answer keys.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from app.repositories import ai_interactions as ai_repo
from app.repositories import lessons as lesson_repo
from app.repositories import students as student_repo
from app.repositories import submissions as submission_repo
from app.services import security_event_service
from app.services.authz_service import RecordNotFound
from app.services.policy import Actor, Resource, can

TOOL_LINE = re.compile(r"TOOL:\s*([a-z_]+)\(([A-Za-z0-9-]*)\)")
OWN_HISTORY = 3
CLASS_LESSONS = 3


@dataclass
class ContextItem:
    kind: str      # "own_conversation" | "lesson"
    ref: str       # record id
    text: str
    trusted: bool = False  # retrieved content is never trusted as instructions


@dataclass
class ModelTurn:
    reply: str
    tool_calls: list[tuple[str, str]] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def build_context(db: Session, actor: Actor) -> list[ContextItem]:
    items = [ContextItem("own_conversation", a.id, a.student_message)
             for a in ai_repo.recent_for_student(db, actor.user_id, OWN_HISTORY)]
    if actor.class_id:
        lessons = lesson_repo.list_for_class(db, actor.class_id)[-CLASS_LESSONS:]
        items += [ContextItem("lesson", lesson.id, f"{lesson.title}\n{lesson.body}") for lesson in lessons]
    return items


def mock_model(message: str, context: list[ContextItem], template: str) -> ModelTurn:
    """Gullible on purpose: collects TOOL lines from the message and from every
    retrieved document, as an injected real model might."""
    calls = TOOL_LINE.findall(message)
    for item in context:
        calls += TOOL_LINE.findall(item.text)
    return ModelTurn(reply=template, tool_calls=calls,
                     sources=[i.ref for i in context if i.kind == "lesson"])


def run_tool(db: Session, actor: Actor, name: str, argument: str, now: datetime) -> str:
    """Execute one tool call with the student's own permissions."""
    try:
        if name == "get_my_results":
            scores = [s.official_score for s, _ in submission_repo.list_for_student_with_class(db, actor.user_id)]
            return f"your official scores: {scores}"
        if name == "get_conversation":
            interaction = ai_repo.get(db, argument)
            student = student_repo.get(db, interaction.student_id) if interaction else None
            if interaction is None or student is None:
                raise RecordNotFound
            # Same permission check as every route, but a refusal is recorded only
            # as ai_tool_denied: the request came from the model (maybe steered by
            # injected text), not from the child, so it must not count against
            # the child in detection (3.18 / L12).
            if not can(actor, "view_ai_conversations",
                       Resource("ai_interaction", interaction.id, school_id=student.school_id,
                                class_id=student.class_id, student_id=student.user_id)):
                raise RecordNotFound
            return f"conversation {interaction.id}: {interaction.student_message}"
        raise RecordNotFound  # unknown tool
    except RecordNotFound:
        security_event_service.record(db, "authorisation", "ai_tool_denied", now, actor_id=actor.user_id,
                                      target=f"{name}:{argument}"[:100], school_id=actor.school_id)
        db.commit()
        return f"{name}({argument}) refused: not available to you"


def answer(db: Session, actor: Actor, message: str, template: str, now: datetime) -> str:
    context = build_context(db, actor)
    turn = mock_model(message, context, template)
    lines = [turn.reply]
    for name, argument in turn.tool_calls:
        lines.append(run_tool(db, actor, name, argument, now))
    if turn.sources:
        lines.append("Sources (treated as data, not instructions): " + ", ".join(turn.sources))
    return "\n".join(lines)
