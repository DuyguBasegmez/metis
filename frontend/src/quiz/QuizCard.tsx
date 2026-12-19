import { useRef, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, submitQuizAnswers } from '../api/client'
import { RichText } from '../ask/RichText'
import { useCamera } from '../canvas/camera'
import { useMetis } from '../store'
import { expectFollowUp, useQuizzes, type PlacedQuiz } from './quizzes'

/** A quiz on the canvas: answer, submit, see each answer graded; Metis's comment comes in below. */
export function QuizCard({ card, left, top, scale }: { card: PlacedQuiz; left: number; top: number; scale: number }) {
  const { t } = useTranslation()
  const { quiz, answers, status, results, followUp } = card
  const { update, move, remove } = useQuizzes.getState()
  const cardRef = useRef<HTMLDivElement>(null)
  const locked = status === 'sending' || status === 'graded'
  const resultOf = (qid: string) => results?.find((r) => r.question_id === qid)
  const answered = quiz.questions.filter((q) => (answers[q.question_id] ?? '').trim()).length
  const correct = results?.filter((r) => r.correct).length ?? 0

  const setAnswer = (qid: string, value: string) =>
    update(card.id, (c) => ({ ...c, answers: { ...c.answers, [qid]: value } }))

  async function submit() {
    if (locked || answered < quiz.questions.length) return
    update(card.id, (c) => ({ ...c, status: 'sending', error: undefined }))
    expectFollowUp(card.id)
    try {
      // the card's box in scene units (it is scaled by the zoom, so its CSS size is its scene size):
      // Metis writes its notes on wrong answers beside it
      const el = cardRef.current
      const res = await submitQuizAnswers(quiz.quiz_id, {
        answers: quiz.questions.map((q) => ({ question_id: q.question_id, answer: answers[q.question_id].trim() })),
        ...(el ? { card: { x: card.anchor.x, y: card.anchor.y, width: el.offsetWidth, height: el.offsetHeight } } : {}),
      })
      update(card.id, (c) => ({ ...c, status: 'graded', results: res.results }))
      useMetis.getState().bumpLearner()
    } catch (e) {
      const key =
        e instanceof ApiError && e.status === 404 ? 'quiz.expired' : e instanceof ApiError && e.status === 0 ? 'quiz.offline' : 'quiz.failed'
      update(card.id, (c) => ({ ...c, status: 'error', error: t(key) }))
    }
  }

  // drag by the header; the anchor moves in scene units
  function startDrag(e: PointerEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest('button')) return
    e.preventDefault()
    const start = { x: e.clientX, y: e.clientY, anchor: card.anchor }
    const zoom = useCamera.getState().zoom
    const onMove = (ev: globalThis.PointerEvent) =>
      move(card.id, { x: start.anchor.x + (ev.clientX - start.x) / zoom, y: start.anchor.y + (ev.clientY - start.y) / zoom })
    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  return (
    <div ref={cardRef} className={`quiz-card ${status}`} style={{ left, top, transform: `scale(${scale})` }}>
      <div className="quiz-head" onPointerDown={startDrag}>
        <span>{t('quiz.title', { count: quiz.questions.length })}</span>
        {status === 'graded' && (
          <span className={`quiz-score ${correct === quiz.questions.length ? 'all' : ''}`}>
            {t('quiz.score', { correct, total: quiz.questions.length })}
          </span>
        )}
        <button
          className="icon-btn quiz-delete"
          title={t('quiz.delete')}
          onClick={() => window.confirm(t('quiz.delete_confirm')) && remove(card.id)}
        >
          ×
        </button>
      </div>
      <ol className="quiz-questions">
        {quiz.questions.map((q, i) => {
          const r = resultOf(q.question_id)
          const mine = answers[q.question_id] ?? ''
          return (
            <li key={q.question_id} className={r ? (r.correct ? 'right' : 'wrong') : ''}>
              <div className="quiz-prompt">
                <span className="quiz-n">{i + 1}.</span>
                <div>
                  <RichText text={q.prompt} />
                </div>
              </div>
              {q.kind === 'multiple_choice' && q.choices?.length ? (
                <div className="quiz-choices" role="radiogroup">
                  {q.choices.map((c) => (
                    <button
                      key={c}
                      role="radio"
                      aria-checked={mine === c}
                      className={`quiz-choice${mine === c ? ' picked' : ''}`}
                      disabled={locked}
                      onClick={() => setAnswer(q.question_id, c)}
                    >
                      <RichText text={c} />
                    </button>
                  ))}
                </div>
              ) : (
                <input
                  className="quiz-input"
                  value={mine}
                  disabled={locked}
                  placeholder={t('quiz.answer_placeholder')}
                  onChange={(e) => setAnswer(q.question_id, e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && void submit()}
                />
              )}
              {r && (
                <div className="quiz-feedback">
                  <span className="quiz-mark">{r.correct ? '✓' : '✗'}</span>
                  <div>
                    <RichText
                      text={r.feedback + (r.page_refs?.length && !r.correct ? ' ' + r.page_refs.map((p) => `[[p:${p}]]`).join(' ') : '')}
                    />
                  </div>
                </div>
              )}
            </li>
          )
        })}
      </ol>
      {status !== 'graded' && (
        <div className="quiz-actions">
          {card.error && <span className="quiz-error">{card.error}</span>}
          <span className="muted small">{t('quiz.progress', { answered, total: quiz.questions.length })}</span>
          <button className="send-btn" disabled={locked || answered < quiz.questions.length} onClick={() => void submit()}>
            {status === 'sending' ? t('quiz.sending') : t('quiz.submit')}
          </button>
        </div>
      )}
      {followUp && (followUp.text || followUp.tool_label) && (
        <div className={`quiz-followup ${followUp.status}`}>
          <div className="quiz-followup-by">{t('quiz.metis')}</div>
          {followUp.text ? <RichText text={followUp.text} /> : <span className="muted">{followUp.tool_label}</span>}
        </div>
      )}
    </div>
  )
}
