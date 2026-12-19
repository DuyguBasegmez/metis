"""Owner: B. Learner-model tools: quiz, diagnosis, "what should I study?" (SCOPE-v2.md 5.7, demo 4-5).

Every write goes through `learning.observe` or C's API with an evidence id, so nothing is written
without evidence (I3). The quiz answer key stays in the QuizStore; the model never sees grading.
"""

from __future__ import annotations

import difflib
import re
import uuid
from typing import TYPE_CHECKING, ClassVar, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agent.geometry import _norm as _gnorm
from app.agent.geometry import find_anchor
from app.agent.ids import command_id
from app.agent.learning import Learner, observe
from app.agent.quizzes import KeyEntry, QuizRecord, QuizStore, Verify
from app.contracts.models import Quiz, QuizCommand, QuizQuestion, UICommand
from app.tools.base import ToolError, ToolResult
from app.tools.check import CALCULUS
from app.tools.doc_source import DocumentSource

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


def _plain(v: str) -> str:
    if "$" in v or "\\" in v:
        raise ValueError("quiz text is shown as plain text: use Unicode (x², λ, √), not LaTeX")
    return v


Difficulty = Literal["recall", "apply", "transfer"]
WEAK, STRONG = 0.5, 0.7  # mastery bounds of the difficulty policy
_MATHY = re.compile(r"^[0-9a-zA-Z\s+\-*/^().,=√²³πλ]+$")


def looks_math(answer: str) -> bool:
    """A computed answer (numbers, x, operators), as opposed to a word or a sentence."""
    a = answer.strip()
    return bool(_MATHY.match(a)) and any(c.isdigit() or c in "=^+-*/√²³" for c in a) and len(a.split()) <= 6


CALCULUS_WORDS = re.compile(r"türev|derivative|limit|integral|zincir kural|chain rule|teğet", re.I)


def ground(layout, quote: str) -> str | None:
    """The page's own words for `quote`: its longest run of consecutive page words, if that run covers at
    least 60% of the quote (and 3 words). PDF text of formulas rarely matches what the model writes, so an
    exact match would send most questions back."""
    if layout is None:
        return None
    if find_anchor(layout, quote) is not None:
        return quote
    need = [_gnorm(t) for t in quote.split() if _gnorm(t)]
    words = [w.text for w in layout.words]
    hay = [_gnorm(t) for t in words]
    best, at = 0, 0
    for i in range(len(hay)):
        for j in range(len(need)):
            k = 0
            while i + k < len(hay) and j + k < len(need) and hay[i + k] == need[j + k]:
                k += 1
            if k > best:
                best, at = k, i
    if best >= 3 and best >= 0.6 * len(need):
        return " ".join(words[at : at + best])
    return None


def _norm_text(s: str) -> str:
    return " ".join(re.sub(r"[^\w²³√]+", " ", s.casefold()).split())


def _repeats(q: QuestionIn, prompt: str, key: KeyEntry) -> bool:
    """The same question again: near-identical wording, or the same topic with the same answer."""
    if difflib.SequenceMatcher(None, _norm_text(q.prompt), _norm_text(prompt)).ratio() >= 0.75:
        return True
    return (q.topic.casefold() == key.topic.casefold()
            and _norm_text(q.answer).replace(" ", "") == _norm_text(key.answer).replace(" ", ""))


def _similar(a: str, b: str) -> bool:
    a, b = a.casefold().strip(), b.casefold().strip()
    return a != b and (a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)


class QuestionIn(BaseModel):
    kind: Literal["multiple_choice", "short_answer"]
    prompt: str = Field(min_length=3, description="The question, plain Unicode")
    choices: list[str] | None = Field(default=None, description="2-5 options for multiple_choice")
    answer: str = Field(min_length=1, description="The correct answer (for multiple_choice: one of choices, verbatim)")
    topic: str = Field(min_length=2, description="Short topic name; reuse a name from <learner> when it fits")
    page: int = Field(ge=1, description="The page the question is based on")
    source_quote: str = Field(min_length=3, description="4-10 plain words (not a formula) copied verbatim from "
                              "that page's text in <document>, which the question is based on")
    difficulty: Difficulty = Field(description="recall: restate a definition or fact; apply: use it on a new case; "
                                   "transfer: combine ideas or explain why")
    key_steps: list[str] | None = Field(
        default=None,
        description="Required when the answer is computed by algebra (optional for derivatives and limits, which "
        "cannot be verified): algebra steps from the question's expression to the "
        "answer, one per item, plain math (e.g. ['(x+1)^2', 'x^2+2x+1']). Checked by a symbolic verifier, which "
        "does algebra only: write calculus results after differentiating, without d/dx or lim.",
    )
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
    questions: list[QuestionIn] = Field(min_length=1, max_length=3)


class MakeQuiz:
    name: ClassVar[str] = "make_quiz"
    description: ClassVar[str] = (
        "Show a short quiz (1-3 questions) in the chat panel, based on the student's document. Each question "
        "cites the exact phrase of the page it comes from, has a difficulty that fits the student's mastery of "
        "its topic (weak: recall/apply, strong: apply/transfer), reuses topic names from <learner>, and gives "
        "verifiable algebra steps when its answer is computed, and does not repeat a question the student "
        "already got in this document. Questions that break these rules are sent back "
        "with the reason. The student answers in the quiz card; graded results come back in a new turn. "
        "Never reveal the answers."
    )
    input_model: ClassVar[type[BaseModel]] = MakeQuizInput
    status_label: ClassVar[str] = "Quiz hazırlanıyor"

    def __init__(self, quizzes: QuizStore, learner: Learner, docs: DocumentSource | None = None,
                 verify: Verify | None = None) -> None:
        self.quizzes, self.learner, self.docs, self.verify = quizzes, learner, docs, verify

    async def _mastery(self, doc_id: str) -> dict[str, tuple[str, float, int]]:
        """casefolded topic name → (name, p_mastery, n_obs)."""
        try:
            model = await self.learner.learner_summary(doc_id)
        except Exception:
            return {}
        return {t.name.casefold(): (t.name, t.p_mastery, t.n_obs) for t in model.topics}

    async def _check_key(self, q: QuestionIn) -> tuple[bool | None, str | None]:
        """(key_verified, problem). None: not a computed answer, nothing to verify."""
        if not looks_math(q.answer):
            return None, None
        # The Verifier checks the algebra after the calculus step, never the derivative or limit itself:
        # such a key is never called verified, and key_steps are optional for it.
        calculus = bool(CALCULUS_WORDS.search(q.prompt) or CALCULUS.search(q.prompt))
        if not q.key_steps:
            if calculus:
                return False, None
            return None, "its answer is computed: give key_steps so the key can be verified"
        steps = [s for s in q.key_steps if s.strip()]
        if steps[-1].replace(" ", "") != q.answer.replace(" ", ""):
            steps.append(q.answer)
        if self.verify is None or any(CALCULUS.search(s) for s in steps):
            return False, None  # cannot verify (no verifier, or calculus notation): allowed, marked unverified
        kind = "equation" if all("=" in s for s in steps) else "expr"
        try:
            res = await self.verify(steps, kind)
        except Exception:
            return False, None
        bad = [t.i for t in res.transitions if t.status == "not_equivalent"]
        if bad:
            return None, f"key_steps step {bad[0]} does not follow from step {bad[0] - 1}: the answer key is wrong"
        return (not calculus) and all(t.status == "equivalent" for t in res.transitions), None

    async def run(self, args: MakeQuizInput, ctx: TurnCtx) -> ToolResult:
        mastery = await self._mastery(ctx.doc_id)
        asked = await self.quizzes.asked(ctx.doc_id)
        problems: list[str] = []
        checked = []
        for i, q in enumerate(args.questions, start=1):
            # 1. grounded in the document
            layout = await self.docs.page_layout(ctx.doc_id, q.page) if self.docs is not None else None
            if self.docs is not None:
                found = ground(layout, q.source_quote)
                if found is None:
                    problems.append(f"question {i}: source_quote was not found on p.{q.page}; copy 4-10 plain "
                                    "words (not a formula) from that page's text")
                else:
                    q.source_quote = found  # the page's own words, so the quiz turn can highlight them
            # 5. no repeats, across quizzes or inside this one
            earlier = [(p, k) for p, k in asked] + [
                (o.prompt, KeyEntry(o.answer, o.topic)) for o in args.questions[: i - 1]]
            dup = next((p for p, k in earlier if _repeats(q, p, k)), None)
            if dup:
                problems.append(f"question {i}: the student already got this question ({dup[:80]!r}); ask about "
                                "a different idea, case or page")
            # 3. one name per topic
            same = next((name for k, (name, _, _) in mastery.items() if _similar(k, q.topic)), None)
            if same:
                problems.append(f"question {i}: use the existing topic name {same!r} instead of {q.topic!r}")
            # 2. difficulty fits mastery
            known = mastery.get(q.topic.casefold())
            if known and known[2] > 0:
                p = known[1]
                if p < WEAK and q.difficulty == "transfer":
                    problems.append(f"question {i}: {q.topic!r} is weak ({p:.0%}); ask recall or apply")
                if p > STRONG and q.difficulty == "recall":
                    problems.append(f"question {i}: {q.topic!r} is strong ({p:.0%}); ask apply or transfer")
            # 4. a computed key must hold
            verified, problem = await self._check_key(q)
            if problem:
                problems.append(f"question {i}: {problem}")
            checked.append(verified)
        if problems:
            raise ToolError("Quiz not shown. Fix and call make_quiz again:\n- " + "\n- ".join(problems))

        quiz_id = f"quiz-{uuid.uuid4().hex[:10]}"
        questions, key, summary = [], {}, []
        for i, (q, verified) in enumerate(zip(args.questions, checked), start=1):
            qid = f"q{i}"
            questions.append(QuizQuestion(question_id=qid, kind=q.kind, prompt=q.prompt, choices=q.choices,
                                          page_refs=[q.page]))
            key[qid] = KeyEntry(q.answer, q.topic, q.explanation, q.difficulty, q.page, q.source_quote, verified)
            summary.append(f"{qid}: {q.difficulty}, {q.topic}, p.{q.page}, key "
                           + {True: "verified", False: "not verifiable (calculus step)",
                              None: "n/a (not computed)"}[verified])
            try:  # SCOPE 4.6: topics are created at quiz generation
                await self.learner.upsert_topic(ctx.doc_id, q.topic, [q.page])
            except Exception:
                pass  # created again when the answer is graded
        await self.quizzes.add(QuizRecord(quiz_id, ctx.doc_id, questions, key))
        cmd = QuizCommand(command_id=command_id(), cmd="quiz", quiz=Quiz(quiz_id=quiz_id, questions=questions))
        return ToolResult(
            model_text=f"Quiz {quiz_id} is on screen:\n" + "\n".join(summary) + "\nTell the student to answer in "
            "the quiz card. Do not reveal or hint at the answers in this turn.",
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
