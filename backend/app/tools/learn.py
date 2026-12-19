"""Owner: B. Learner-model tools: quiz, diagnosis, "what should I study?" (SCOPE-v2.md 5.7, demo 4-5).

Every write goes through `learning.observe` or C's API with an evidence id, so nothing is written
without evidence (I3). The quiz answer key stays in the QuizStore; the model never sees grading.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, ClassVar, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agent.ids import command_id
from app.agent.learning import Learner, observe
from app.agent.quizzes import KeyEntry, QuizRecord, QuizStore
from app.contracts.models import Quiz, QuizCommand, QuizQuestion, UICommand
from app.tools.base import ToolError, ToolResult

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


def _plain(v: str) -> str:
    if "$" in v or "\\" in v:
        raise ValueError("quiz text is shown as plain text: use Unicode (x², λ, √), not LaTeX")
    return v


class QuestionIn(BaseModel):
    kind: Literal["multiple_choice", "short_answer"]
    prompt: str = Field(min_length=3, description="The question, plain Unicode")
    choices: list[str] | None = Field(default=None, description="2-5 options for multiple_choice")
    answer: str = Field(min_length=1, description="The correct answer (for multiple_choice: one of choices, verbatim)")
    topic: str = Field(min_length=2, description="Short topic name, reused across quizzes (e.g. 'Zincir kuralı')")
    page_refs: list[int] = Field(default_factory=list, description="Pages the question is about")
    explanation: str = Field(default="", description="One sentence the grader may use; never shown before grading")

    @field_validator("prompt", "answer")
    @classmethod
    def _plain_text(cls, v: str) -> str:
        return _plain(v)

    @model_validator(mode="after")
    def _choices(self):
        if self.kind == "multiple_choice":
            if not self.choices or not 2 <= len(self.choices) <= 5:
                raise ValueError("multiple_choice needs 2-5 choices")
            if self.answer not in self.choices:
                raise ValueError("answer must be one of the choices, verbatim")
            for c in self.choices:
                _plain(c)
        return self


class MakeQuizInput(BaseModel):
    questions: list[QuestionIn] = Field(min_length=1, max_length=4)


class MakeQuiz:
    name: ClassVar[str] = "make_quiz"
    description: ClassVar[str] = (
        "Show a short quiz (1-3 questions) in the chat panel on the pages in view. The student answers in "
        "the quiz card; grading is automatic and the results come back to you in a new turn. Never reveal "
        "the answers. Use it when the student asks to be tested or your goal is a quick check question."
    )
    input_model: ClassVar[type[BaseModel]] = MakeQuizInput
    status_label: ClassVar[str] = "Quiz hazırlanıyor"

    def __init__(self, quizzes: QuizStore, learner: Learner) -> None:
        self.quizzes, self.learner = quizzes, learner

    async def run(self, args: MakeQuizInput, ctx: TurnCtx) -> ToolResult:
        quiz_id = f"quiz-{uuid.uuid4().hex[:10]}"
        questions, key = [], {}
        for i, q in enumerate(args.questions, start=1):
            qid = f"q{i}"
            questions.append(QuizQuestion(question_id=qid, kind=q.kind, prompt=q.prompt, choices=q.choices,
                                          page_refs=q.page_refs))
            key[qid] = KeyEntry(q.answer, q.topic, q.explanation)
            try:  # SCOPE 4.6: topics are created at quiz generation
                await self.learner.upsert_topic(ctx.doc_id, q.topic, q.page_refs)
            except Exception:
                pass  # created again when the answer is graded
        await self.quizzes.add(QuizRecord(quiz_id, ctx.doc_id, questions, key))
        cmd = QuizCommand(command_id=command_id(), cmd="quiz", quiz=Quiz(quiz_id=quiz_id, questions=questions))
        topics = ", ".join(sorted({q.topic for q in args.questions}))
        return ToolResult(
            model_text=f"Quiz {quiz_id} is on screen ({len(questions)} questions; topics: {topics}). Tell the "
            "student to answer in the quiz card. Do not reveal or hint at the answers in this turn.",
            ui_commands=[UICommand(root=cmd)], label=f"{len(questions)} soruluk quiz hazır", evidence_ref=quiz_id,
        )


class HypothesisIn(BaseModel):
    text: str = Field(min_length=5, description="What the student might believe or have done, one sentence")
    prob: float = Field(ge=0, le=1)


class RecordHypothesesInput(BaseModel):
    topic: str = Field(min_length=2)
    evidence_id: str = Field(description="The evidence the hypotheses explain (from a check or quiz result)")
    hypotheses: list[HypothesisIn] = Field(min_length=2, max_length=3)


class RecordHypotheses:
    name: ClassVar[str] = "record_hypotheses"
    description: ClassVar[str] = (
        "After a wrong answer or a verified mistake whose cause is unclear, record 2-3 competing explanations "
        "(e.g. a misconception vs. a slip) for that evidence. Then ask the student exactly ONE short question "
        "whose answer tells them apart, and call resolve_hypotheses when they answer."
    )
    input_model: ClassVar[type[BaseModel]] = RecordHypothesesInput
    status_label: ClassVar[str] = "Hatanın nedeni düşünülüyor"

    def __init__(self, learner: Learner) -> None:
        self.learner = learner

    async def run(self, args: RecordHypothesesInput, ctx: TurnCtx) -> ToolResult:
        try:
            topic_id = await self.learner.upsert_topic(ctx.doc_id, args.topic, [])
            ids = await self.learner.record_hypotheses(topic_id, [h.model_dump() for h in args.hypotheses],
                                                      [args.evidence_id])
        except ValueError as e:  # LearnerError: unknown evidence id, no evidence (I3), ...
            raise ToolError(str(e)) from e
        listed = "\n".join(f"- {i}: {h.text} ({h.prob:.0%})" for i, h in zip(ids, args.hypotheses))
        return ToolResult(model_text=f"Recorded on {args.topic!r}:\n{listed}\nNow ask ONE discriminating question.",
                          label="İki olası neden kaydedildi", evidence_ref=args.evidence_id)


class ResolveInput(BaseModel):
    topic: str = Field(min_length=2)
    answer_was_correct: bool = Field(description="Whether the student's answer to your diagnostic question was right")
    confirmed: list[str] = Field(default_factory=list, description="Hypothesis ids the answer supports")
    rejected: list[str] = Field(default_factory=list, description="Hypothesis ids the answer rules out")
    note: str = Field(default="", description="One sentence: what the answer showed")


class ResolveHypotheses:
    name: ClassVar[str] = "resolve_hypotheses"
    description: ClassVar[str] = (
        "The student answered your diagnostic question: record that answer as evidence and confirm or reject "
        "the hypotheses it decides."
    )
    input_model: ClassVar[type[BaseModel]] = ResolveInput
    status_label: ClassVar[str] = "Tanı kaydediliyor"

    def __init__(self, learner: Learner) -> None:
        self.learner = learner

    async def run(self, args: ResolveInput, ctx: TurnCtx) -> ToolResult:
        if not args.confirmed and not args.rejected:
            raise ToolError("Give at least one hypothesis id to confirm or reject.")
        diag_id = f"diag-{uuid.uuid4().hex[:10]}"
        try:
            obs = await observe(self.learner, ctx.doc_id, args.topic, [], "diagnostic", diag_id,
                                args.answer_was_correct, args.note or None)
            for hid in args.confirmed:
                await self.learner.set_hypothesis_status(hid, "confirmed", obs.evidence_id)
            for hid in args.rejected:
                await self.learner.set_hypothesis_status(hid, "rejected", obs.evidence_id)
        except ValueError as e:
            raise ToolError(str(e)) from e
        return ToolResult(
            model_text=f"Diagnostic evidence {obs.evidence_id} recorded; confirmed {args.confirmed}, rejected "
            f"{args.rejected}. Mastery of {args.topic!r} is now {obs.p_mastery:.0%}.",
            label="Tanı kaydedildi", evidence_ref=obs.evidence_id,
        )


class StudyOverviewInput(BaseModel):
    max_topics: int = Field(default=3, ge=1, le=5)


class StudyOverview:
    name: ClassVar[str] = "study_overview"
    description: ClassVar[str] = (
        "What should the student study? Returns the weakest topics with their mastery, the evidence behind "
        "it (quiz answers, checked work, diagnostic answers) and their pages. Answer only from this."
    )
    input_model: ClassVar[type[BaseModel]] = StudyOverviewInput
    status_label: ClassVar[str] = "Öğrenme durumun inceleniyor"

    def __init__(self, learner: Learner) -> None:
        self.learner = learner

    async def run(self, args: StudyOverviewInput, ctx: TurnCtx) -> ToolResult:
        try:
            model = await self.learner.learner_summary(ctx.doc_id)
        except ValueError as e:
            raise ToolError(str(e)) from e
        observed = [t for t in model.topics if t.n_obs]
        if not observed:
            return ToolResult(model_text="No evidence yet: no quiz answers or checked work. Suggest a short quiz.",
                              label="Henüz kanıt yok")
        rows = []
        for t in observed[: args.max_topics]:
            pages = ", ".join(f"[[p:{p}]]" for p in t.page_refs[:3]) or "no page"
            rows.append(f"{t.name}: mastery {t.p_mastery:.0%} from {t.n_obs} observation(s); pages {pages}")
            for e in await self.learner.topic_evidence(t.topic_id, limit=4):
                verdict = "right" if e["correct"] else "wrong"
                rows.append(f"  - {e['kind']} {verdict}" + (f": {e['note']}" if e.get("note") else ""))
            for h in t.hypotheses:
                if h.status != "rejected":
                    rows.append(f"  - {h.status} hypothesis ({h.prob:.0%}): {h.text}")
        return ToolResult(model_text="Weakest first:\n" + "\n".join(rows),
                          label=f"{min(len(observed), args.max_topics)} konu incelendi")
