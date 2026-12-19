import { useTranslation } from 'react-i18next'
import { ApiError, submitQuizAnswers } from '../api/client'
import { RichText } from '../ask/RichText'
import { expectQuizFollowUp, updateQuiz, type QuizCard as Card } from '../ask/threads'

/** A quiz inside an ask box: answer, submit, then see each answer graded with feedback. */
export function QuizCard({ threadId, messageId, card }: { threadId: string; messageId: string; card: Card }) {
  const { t } = useTranslation()
  const { quiz, answers, status, results } = card
  const locked = status === 'sending' || status === 'graded'
  const resultOf = (qid: string) => results?.find((r) => r.question_id === qid)
  const answered = quiz.questions.filter((q) => (answers[q.question_id] ?? '').trim()).length
  const correct = results?.filter((r) => r.correct).length ?? 0

  const setAnswer = (qid: string, value: string) =>
    updateQuiz(threadId, messageId, (c) => ({ ...c, answers: { ...c.answers, [qid]: value } }))

  async function submit() {
    if (locked || answered < quiz.questions.length) return
    updateQuiz(threadId, messageId, (c) => ({ ...c, status: 'sending', error: undefined }))
    expectQuizFollowUp(threadId)
    try {
      const res = await submitQuizAnswers(quiz.quiz_id, {
        answers: quiz.questions.map((q) => ({ question_id: q.question_id, answer: answers[q.question_id].trim() })),
      })
      updateQuiz(threadId, messageId, (c) => ({ ...c, status: 'graded', results: res.results }))
    } catch (e) {
      const key = e instanceof ApiError && e.status === 404 ? 'quiz.expired' : e instanceof ApiError && e.status === 0 ? 'quiz.offline' : 'quiz.failed'
      updateQuiz(threadId, messageId, (c) => ({ ...c, status: 'error', error: t(key) }))
    }
  }

  return (
    <div className={`quiz-card ${status}`}>
      <div className="quiz-head">
        <span>{t('quiz.title', { count: quiz.questions.length })}</span>
        {status === 'graded' && (
          <span className={`quiz-score ${correct === quiz.questions.length ? 'all' : ''}`}>
            {t('quiz.score', { correct, total: quiz.questions.length })}
          </span>
        )}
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
                    <RichText text={r.feedback + (r.page_refs?.length && !r.correct ? ' ' + r.page_refs.map((p) => `[[p:${p}]]`).join(' ') : '')} />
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
    </div>
  )
}
