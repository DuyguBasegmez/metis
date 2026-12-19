import uuid

import pytest
from fastapi.testclient import TestClient

from app.agent.checks import CheckRegistry
from app.agent.hub import StreamHub
from app.agent.learning import learner_context, observe
from app.agent.quizzes import KeyEntry, QuizRecord, QuizStore, grade
from app.agent.turns import TurnCtx
from app.contracts.models import (ChatRequest, Hypothesis, LearnerModel, QuizQuestion, Rect, TopicState, Transition,
                                  VerifyResult)
from app.learner import LearnerError
from app.tools.base import ToolError
from app.tools.learn import (MakeQuiz, MakeQuizInput, RecordHypotheses, RecordHypothesesInput, ResolveHypotheses,
                             ResolveInput, StudyOverview, StudyOverviewInput)

DOC = "d1"


class FakeLearner:
    """Same async functions as app.learner, in memory."""

    def __init__(self):
        self.topics, self.evidence, self.hyps, self.mastery = {}, {}, {}, {}

    async def upsert_topic(self, doc_id, name, page_refs=None):
        tid = next((t for t, v in self.topics.items() if v["name"].lower() == name.lower()), None)
        if tid is None:
            tid = str(uuid.uuid4())
            self.topics[tid] = {"name": name, "pages": set()}
            self.mastery[tid] = [0.3, 0]
        self.topics[tid]["pages"] |= set(page_refs or [])
        return tid

    async def record_evidence(self, topic_id, kind, ref_id, correct, note=None):
        if not ref_id:
            raise LearnerError("needs ref")
        eid = str(uuid.uuid4())
        self.evidence[eid] = {"topic_id": topic_id, "kind": kind, "ref_id": ref_id, "correct": correct, "note": note}
        return eid

    async def update_mastery(self, topic_id, correct):
        m = self.mastery[topic_id]
        m[0] = min(0.99, m[0] + 0.2) if correct else max(0.01, m[0] - 0.2)
        m[1] += 1
        return m[0]

    async def record_hypotheses(self, topic_id, hypotheses, evidence_ids):
        if not evidence_ids or any(e not in self.evidence for e in evidence_ids):
            raise LearnerError("unknown evidence ids")
        ids = []
        for h in hypotheses:
            hid = str(uuid.uuid4())
            self.hyps[hid] = {**h, "topic_id": topic_id, "status": "open"}
            ids.append(hid)
        return ids

    async def set_hypothesis_status(self, hid, status, evidence_id):
        self.hyps[hid]["status"] = status

    async def learner_summary(self, doc_id):
        ts = [TopicState(topic_id=t, name=v["name"], page_refs=sorted(v["pages"]), p_mastery=self.mastery[t][0],
                         n_obs=self.mastery[t][1],
                         hypotheses=[Hypothesis(id=h, text=x["text"], prob=x["prob"], status=x["status"])
                                     for h, x in self.hyps.items() if x["topic_id"] == t])
              for t, v in self.topics.items()]
        return LearnerModel(topics=sorted(ts, key=lambda t: t.p_mastery))

    async def topic_evidence(self, topic_id, limit=10):
        return [{"evidence_id": e, **v} for e, v in self.evidence.items() if v["topic_id"] == topic_id][:limit]

    async def learner_brief(self, doc_id):
        m = await self.learner_summary(doc_id)
        return "Learner (weakest first):\n" + "\n".join(f"- {t.name}: mastery {round(t.p_mastery*100)}%" for t in m.topics)


def ctx():
    req = ChatRequest(doc_id=DOC, visible_pages=[1], viewport=Rect(x=0, y=0, width=800, height=600),
                      viewport_png="iVBORw0KGgo=", message="beni test et")
    return TurnCtx(turn_id="t", doc_id=DOC, cause="chat", goal=None, request=req, hub=StreamHub())


async def fake_verify(lines, kind, problem=None):
    same = lines[0].replace(" ", "").replace("*", "") == lines[1].replace(" ", "").replace("*", "")
    swapped = sorted(lines[0].replace(" ", "")) == sorted(lines[1].replace(" ", "").replace("*", ""))
    status = "equivalent" if same or swapped else ("unparsed" if any(c.isalpha() and c not in "x" for c in lines[1]) else "not_equivalent")
    return VerifyResult(transitions=[Transition(i=2, status=status, method="symbolic")],
                        first_error_line=2 if status == "not_equivalent" else None)


MC = {"kind": "multiple_choice", "prompt": "Av = λv ise λ neye denir?", "choices": ["özdeğer", "özvektör", "iz"],
      "answer": "özdeğer", "topic": "Özdeğerler", "page": 1, "difficulty": "recall",
      "source_quote": "The scalar λ is called the eigenvalue"}
CALC = {"kind": "short_answer", "prompt": "(x+1)² ifadesini aç.", "answer": "x^2+2x+1", "topic": "Cebir",
        "page": 1, "difficulty": "apply", "source_quote": "Let A be an n x n matrix",
        "key_steps": ["(x+1)^2", "(x+1)(x+1)", "x^2+2x+1"]}


def quiz_tool(store=None, learner=None):
    from app.tools.doc_source import StubDocumentSource

    return MakeQuiz(store or QuizStore(), learner or FakeLearner(), StubDocumentSource(), fake_key_verify)


async def fake_key_verify(lines, kind, problem=None):
    import sympy

    from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application, parse_expr,
                                            standard_transformations)

    def parse(s):
        return parse_expr(s, transformations=standard_transformations + (implicit_multiplication_application,
                                                                          convert_xor))

    ts = []
    for i in range(2, len(lines) + 1):
        ok = sympy.simplify(parse(lines[i - 2]) - parse(lines[i - 1])) == 0
        ts.append(Transition(i=i, status="equivalent" if ok else "not_equivalent", method="symbolic"))
    return VerifyResult(transitions=ts, first_error_line=next((t.i for t in ts if t.status == "not_equivalent"), None))


# ---------------------------------------------------------------- I3

async def test_observe_needs_evidence_ref():
    with pytest.raises(LearnerError, match="I3"):
        await observe(FakeLearner(), DOC, "T", [], "quiz", "", True)


# ---------------------------------------------------------------- quiz

async def test_make_quiz_shows_questions_but_keeps_answers_on_server():
    store, learner = QuizStore(), FakeLearner()
    r = await quiz_tool(store, learner).run(MakeQuizInput(questions=[MC, CALC]), ctx())
    cmd = r.ui_commands[0].root
    assert cmd.cmd == "quiz" and cmd.quiz.questions[0].choices == ["özdeğer", "özvektör", "iz"]
    assert "x^2+2x+1" not in cmd.model_dump_json() and "answer" not in cmd.quiz.questions[0].model_dump()
    rec = await store.get(cmd.quiz.quiz_id)
    assert rec.key["q1"].answer == "özdeğer" and rec.key["q1"].key_verified is None  # a word: nothing to verify
    assert rec.key["q2"].key_verified is True and rec.key["q2"].source_page == 1
    assert "q2: apply, Cebir, p.1, key verified" in r.model_text and learner.topics


async def test_quiz_rejects_ungrounded_wrong_key_bad_difficulty_and_duplicate_topic():
    learner = FakeLearner()
    for _ in range(2):  # Özdeğerler: two wrong answers -> weak
        await observe(learner, DOC, "Özdeğerler", [1], "quiz", "att-x", False)
    bad = [
        {**MC, "source_quote": "this sentence is not on the page", "difficulty": "apply"},
        {**CALC, "key_steps": ["(x+1)^2", "x^2+1"], "answer": "x^2+1"},
        {**MC, "difficulty": "transfer"},
    ]
    with pytest.raises(ToolError) as e:
        await quiz_tool(learner=learner).run(MakeQuizInput(questions=bad), ctx())
    msg = str(e.value)
    assert "question 1: source_quote was not found" in msg
    assert "question 2: key_steps step 2 does not follow" in msg
    assert "question 3: 'Özdeğerler' is weak" in msg
    with pytest.raises(ToolError, match="existing topic name 'Özdeğerler'"):
        await quiz_tool(learner=learner).run(MakeQuizInput(questions=[{**MC, "topic": "Özdeğer"}]), ctx())
    with pytest.raises(ToolError, match="give key_steps"):
        await quiz_tool().run(MakeQuizInput(questions=[{**CALC, "key_steps": None}]), ctx())


def test_quiz_input_validation():
    with pytest.raises(ValueError, match="one of the choices"):
        MakeQuizInput(questions=[{**MC, "answer": "determinant"}])
    with pytest.raises(ValueError, match="LaTeX"):
        MakeQuizInput(questions=[{**MC, "prompt": "$\\lambda$ nedir?"}])


async def test_grading_exact_verifier_llm_and_ungraded():
    mc = QuizQuestion(question_id="q1", kind="multiple_choice", prompt="?", choices=["2x", "x"], page_refs=[3])
    assert (await grade(mc, KeyEntry("2x", "T"), "2x", fake_verify, None)).correct is True
    wrong = await grade(mc, KeyEntry("2x", "T"), "x", fake_verify, None)
    assert wrong.correct is False and "2x" not in wrong.feedback and "s.3" in wrong.feedback

    sa = QuizQuestion(question_id="q2", kind="short_answer", prompt="?", page_refs=[])
    assert (await grade(sa, KeyEntry("2x", "T"), "x*2", fake_verify, None)).method == "verifier"
    assert (await grade(sa, KeyEntry("2x", "T"), "3x", fake_verify, None)).correct is False

    class Msg:
        def __init__(self, t):
            self.content = [type("B", (), {"type": "text", "text": t})()]

    async def judge(**kw):
        assert "<student_answer>" in kw["messages"][0]["content"]
        return Msg('{"correct": true, "feedback": "Doğru, eğim."}')

    g = await grade(sa, KeyEntry("teğetin eğimi", "T"), "teğet doğrusunun eğimi", fake_verify, judge)
    assert (g.correct, g.method) == (True, "llm")
    assert (await grade(sa, KeyEntry("teğetin eğimi", "T"), "bilmem", fake_verify, None)).correct is None


def test_quiz_endpoint_grades_records_evidence_and_wakes_gate(monkeypatch):
    import asyncio

    import app.api.quizzes as api
    from app.agent.runtime import decisions
    from app.main import app

    learner, store = FakeLearner(), QuizStore()
    monkeypatch.setattr(api, "learner", learner)
    monkeypatch.setattr(api, "quizzes", store)
    monkeypatch.setattr(api.gate, "learner", learner)
    q = QuizQuestion(question_id="q1", kind="multiple_choice", prompt="?", choices=["2x", "x"], page_refs=[1])
    asyncio.run(store.add(QuizRecord("quiz-1", "qdoc", [q], {"q1": KeyEntry("2x", "Türev kuralları")})))

    client = TestClient(app)
    r = client.post("/api/quizzes/quiz-1/answers", json={"answers": [{"question_id": "q1", "answer": "x"}]})
    assert r.status_code == 200
    res = r.json()["results"][0]
    assert res["correct"] is False and res["attempt_id"].startswith("att-")
    ev = next(iter(learner.evidence.values()))
    assert (ev["kind"], ev["ref_id"], ev["correct"]) == ("quiz", res["attempt_id"], False)
    last = decisions.entries("qdoc")[-1]
    assert last.trigger == "quiz_answered" and last.chosen == "step_in_now"
    assert client.post("/api/quizzes/nope/answers", json={"answers": []}).status_code == 404

    # with the card's position, the follow-up turn may write in the column beside it
    started = {}
    monkeypatch.setattr(api.gate.turns, "start", lambda doc, cause, **kw: started.update(kw) or "t")
    asyncio.run(store.add(QuizRecord("quiz-2", "qdoc", [q], {"q1": KeyEntry("2x", "Türev kuralları")})))
    card = {"x": 1000, "y": 200, "width": 380, "height": 500}
    client.post("/api/quizzes/quiz-2/answers", json={"answers": [{"question_id": "q1", "answer": "x"}], "card": card})
    assert started["free_area"].x == 1000 + 380 + 24 and started["anchor"].y == 200
    assert "beside the quiz card" in started["goal"]


# ---------------------------------------------------------------- diagnosis and study

async def test_diagnosis_records_then_resolves_with_evidence():
    learner = FakeLearner()
    obs = await observe(learner, DOC, "Zincir kuralı", [2], "check", "chk-1", False, "line 3 wrong")
    r = await RecordHypotheses(learner).run(RecordHypothesesInput(topic="Zincir kuralı", evidence_id=obs.evidence_id,
        hypotheses=[{"text": "İç fonksiyonun türevini unutuyor", "prob": 0.6},
                    {"text": "Dikkatsizlik, kuralı biliyor", "prob": 0.4}]), ctx())
    ids = list(learner.hyps)
    assert "ONE" in r.model_text and len(ids) == 2
    with pytest.raises(ToolError):
        await RecordHypotheses(learner).run(RecordHypothesesInput(topic="Zincir kuralı", evidence_id="nope",
            hypotheses=[{"text": "aaaaa", "prob": 0.5}, {"text": "bbbbb", "prob": 0.5}]), ctx())
    await ResolveHypotheses(learner).run(ResolveInput(topic="Zincir kuralı", answer_was_correct=False,
                                                      confirmed=[ids[0]], rejected=[ids[1]]), ctx())
    assert [h["status"] for h in learner.hyps.values()] == ["confirmed", "rejected"]
    assert [e["kind"] for e in learner.evidence.values()] == ["check", "diagnostic"]


async def test_study_overview_cites_evidence_and_pages():
    learner = FakeLearner()
    r = await StudyOverview(learner).run(StudyOverviewInput(), ctx())
    assert "No evidence yet" in r.model_text
    await observe(learner, DOC, "Zincir kuralı", [2], "quiz", "att-1", False, "quiz: ... answered 'x'")
    r = await StudyOverview(learner).run(StudyOverviewInput(), ctx())
    assert "Zincir kuralı" in r.model_text and "[[p:2]]" in r.model_text and "quiz wrong" in r.model_text


async def test_learner_context_never_fails_a_turn():
    class Broken:
        async def learner_brief(self, doc_id):
            raise LearnerError("bad document id")

    assert "no observations" in await learner_context(Broken(), DOC)
    assert "Teaching notes" in await learner_context(FakeLearner(), DOC, notes=["Geometrik açıklama işe yarıyor"])


# ---------------------------------------------------------------- check-my-work evidence

async def test_check_with_topic_writes_check_evidence():
    from tests.test_check_work import FakeVision, ctx as check_ctx, fake_verify as check_verify, strokes
    from app.tools.check import CheckHandwrittenWork, CheckWorkInput, HandwritingBlocks

    learner = FakeLearner()
    tool = CheckHandwrittenWork(CheckRegistry(), HandwritingBlocks(), FakeVision(["2x + 3 = 9", "2x = 6", "x = 4"]),
                                check_verify, learner)
    r = await tool.run(CheckWorkInput(topic="Doğrusal denklemler"), check_ctx(strokes()))
    ev = next(iter(learner.evidence.values()))
    assert (ev["kind"], ev["ref_id"], ev["correct"]) == ("check", r.evidence_ref, False)
    assert "Learner evidence" in r.model_text


async def test_tutor_turn_carries_learner_block():
    from app.agent.decision_log import DecisionLog
    from app.agent.history import ConversationStore
    from app.agent.tutor import Tutor
    from app.agent.turns import TurnManager
    from app.tools.doc_source import StubDocumentSource
    from tests.fakes import ScriptedLLM, message, text

    learner = FakeLearner()
    await observe(learner, DOC, "Özdeğerler", [1], "quiz", "att-9", False)
    hub, history = StreamHub(), ConversationStore()
    decisions = DecisionLog(hub)
    tutor = Tutor(ScriptedLLM(message(text("ok"))), [], StubDocumentSource(), history, decisions, learner=learner)
    turns = TurnManager(hub, tutor, decisions)
    turns.start(DOC, "chat", request=ctx().request)
    await turns.drain()
    sent = history.messages(DOC)[0]["content"][-1]["text"]
    assert "<learner>" in sent and "Özdeğerler" in sent


def test_calculus_lines_never_reach_the_verifier():
    from app.tools.check import verifiable

    assert verifiable("d/dx(x^3) = 3x^2") == "" and verifiable("f'(x) = 2x") == "" and verifiable("dy/dx = 2x") == ""
    assert verifiable("2x + 3 = 11") == "2x + 3 = 11"


async def test_quiz_rejects_repeats_and_never_calls_a_calculus_key_verified():
    store = QuizStore()
    await quiz_tool(store).run(MakeQuizInput(questions=[MC]), ctx())
    reworded = {**MC, "prompt": "Av = λv ise λ'ya ne denir?"}
    same_answer = {**MC, "prompt": "Bir matrisin vektörü yalnızca ölçeklediği skaler nedir?", "choices": ["özdeğer", "iz", "rank"]}
    for q in (reworded, same_answer):
        with pytest.raises(ToolError, match="already got this question"):
            await quiz_tool(store).run(MakeQuizInput(questions=[q]), ctx())
    with pytest.raises(ToolError, match="question 2: the student already got"):  # repeat inside one quiz
        await quiz_tool().run(MakeQuizInput(questions=[CALC, {**CALC, "prompt": "(x+1)² ifadesini açınız."}]), ctx())

    deriv = {**CALC, "prompt": "f(x) = (x+1)³ ise türevi nedir?", "answer": "3x^2+6x+3",
             "key_steps": ["3(x+1)^2", "3x^2+6x+3"]}
    r = await quiz_tool().run(MakeQuizInput(questions=[deriv]), ctx())
    assert "key not verifiable (calculus step)" in r.model_text
    with pytest.raises(ToolError, match="answer key is wrong"):  # broken algebra after the derivative is still caught
        await quiz_tool().run(MakeQuizInput(questions=[{**deriv, "key_steps": ["3(x+1)^2", "3x^2+3"],
                                                        "answer": "3x^2+3"}]), ctx())


async def test_grounding_accepts_a_close_quote_and_keeps_the_page_words():
    from app.tools.doc_source import StubDocumentSource
    from app.tools.learn import ground

    layout = await StubDocumentSource().page_layout(DOC, 1)
    assert ground(layout, "The scalar λ is called the eigenvalue of the matrix") == "The scalar λ is called the eigenvalue"
    assert ground(layout, "λ ifadesine özdeğer denir") is None
    r = await quiz_tool().run(MakeQuizInput(questions=[{**CALC, "prompt": "f(x) = x³ ise türevi nedir?",
                                                        "answer": "3x^2", "key_steps": None}]), ctx())
    assert "not verifiable (calculus step)" in r.model_text  # no key_steps needed for a derivative


def test_quiz_turns_reply_in_the_panel_not_only_on_the_board():
    from app.agent.tutor import Tutor

    quiz = TurnCtx(turn_id="t", doc_id=DOC, cause="quiz", goal="give feedback", request=None, hub=StreamHub())
    offer = TurnCtx(turn_id="t", doc_id=DOC, cause="offer", goal="explain", request=None, hub=StreamHub())
    assert "with the quiz card" in Tutor._instruction(quiz) and "no chat box" not in Tutor._instruction(quiz)
    assert "no chat box" in Tutor._instruction(offer)
    # the card is on the canvas: the hints go beside it, the reply on the card stays one sentence
    quiz.free_area = Rect(x=900, y=100, width=400, height=600)
    assert "beside the card" in Tutor._instruction(quiz) and "one short sentence" in Tutor._instruction(quiz)
