import type {
  ChatRequest, DecisionLogEntry, EventAccepted, LearnerModel, MetisEvent, QuizAnswers, QuizResult, Rect, TurnAccepted, UICommand,
} from '../contracts'
import { ApiError } from '../api/client'
import { wrapText } from '../commands/geometry'
import { NOTE_WRAP_CHARS } from '../commands/style'
import { useMetis } from '../store'
import { dispatch } from './dispatcher'

// Stands in for B's agent in ?mock mode: accepts a chat like POST /api/chat and plays a
// scripted turn on the "stream". Replies are canned; they exercise the UI and the command
// player with real word positions from public/mock/words.json.
//
// Try asking (anywhere):
//   "özdeğer nedir?"   pan, highlight the definition, circle a word + margin note + arrow
//   "kontrol et"       circle your attached marks as a mistake, underline as unverified
//   "şema çiz"         a concept map (mermaid) next to page 1
//   "temizle"          erase everything the mock AI drew
//   anything else      text only
//
// Proactive (add ?dwell=8 to the URL to wait 8 s instead of 30):
//   stay on a page     an offer appears in the margin; accept it and Metis explains the passage
//   write 3+ strokes   and stop: Metis steps in and checks the block (cooldown like I4)

type Word = { page: number; text: string; rect: Rect }

let turnCounter = 0
let wordsCache: Promise<Word[]> | null = null
const drawnIds: string[] = []

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
const aiId = () => {
  const id = `ai-${Math.random().toString(16).slice(2, 10).padEnd(8, '0')}`
  drawnIds.push(id)
  return id
}
const cmdId = () => `c-${Math.random().toString(36).slice(2, 8)}`
const words = () => (wordsCache ??= fetch('/mock/words.json').then((r) => r.json() as Promise<Word[]>))

/** Rects of a phrase on a page, merged into one rect per text line. */
async function findPhrase(page: number, phrase: string): Promise<Rect[]> {
  const all = (await words()).filter((w) => w.page === page)
  const tokens = phrase.split(/\s+/)
  for (let i = 0; i + tokens.length <= all.length; i++) {
    if (tokens.every((t, k) => all[i + k].text === t)) {
      const lines: Rect[] = []
      for (const w of all.slice(i, i + tokens.length)) {
        const line = lines.find((l) => Math.abs(l.y - w.rect.y) < 3)
        if (line) {
          const right = Math.max(line.x + line.width, w.rect.x + w.rect.width)
          line.x = Math.min(line.x, w.rect.x)
          line.width = right - line.x
          line.height = Math.max(line.height, w.rect.height)
        } else lines.push({ ...w.rect })
      }
      return lines
    }
  }
  console.warn('[mock] phrase not found', phrase)
  return []
}

function marginX(page: number): number {
  const p = useMetis.getState().document?.pages.find((x) => x.n === page)
  return (p?.canvas_x ?? 0) + (p?.width ?? 595) + 40
}

function union(rects: Rect[]): Rect {
  const x1 = Math.min(...rects.map((r) => r.x))
  const y1 = Math.min(...rects.map((r) => r.y))
  const x2 = Math.max(...rects.map((r) => r.x + r.width))
  const y2 = Math.max(...rects.map((r) => r.y + r.height))
  return { x: x1, y: y1, width: x2 - x1, height: y2 - y1 }
}

type Script = { tool: [string, string]; commands: UICommand[]; text: string }

async function eigenvalueScript(): Promise<Script> {
  const def = [
    ...(await findPhrase(1, 'A v = λ v eşitliği sağlanıyorsa, λ sayısına A matrisinin bir özdeğeri,')),
    ...(await findPhrase(1, 'v vektörüne de λ özdeğerine karşılık gelen özvektör denir.')),
  ]
  const [word] = await findPhrase(1, 'özdeğeri,')
  const commands: UICommand[] = [
    { command_id: cmdId(), cmd: 'pan_to', rect: { x: -20, y: 40, width: 1120, height: 520 } },
    { command_id: cmdId(), cmd: 'highlight', ids: def.map(() => aiId()), rects: def, color: 'hl_yellow' },
  ]
  if (word) {
    commands.push({
      command_id: cmdId(),
      cmd: 'annotate',
      kind: 'circle',
      target: word,
      severity: 'note',
      mark_id: aiId(),
      note: { id: aiId(), text: wrapText('λ: vektörün ne kadar uzadığı ya da kısaldığı', NOTE_WRAP_CHARS), at: { x: marginX(1), y: word.y - 40 } },
      arrow_id: aiId(),
    })
  }
  return {
    tool: ['search_document', "'özdeğer' aranıyor…"],
    commands,
    text:
      'Özdeğer, bir vektörün A dönüşümü altında ne kadar uzadığını ya da kısaldığını gösterir [[p:1]]. ' +
      'Tanımı sarıyla işaretledim. Örnek 1\'de karakteristik denklem $\\lambda^2 - 4\\lambda + 3 = 0$ çıkıyor, yani özdeğerler $\\lambda_1 = 1$ ve $\\lambda_2 = 3$. ' +
      'İstersen Soru 2 ile aynı yöntemi deneyelim [[p:2]].',
  }
}

async function checkScript(req: ChatRequest): Promise<Script> {
  const attached = (req.elements_summary ?? []).filter((e) => req.selected_element_ids?.includes(e.id))
  const commands: UICommand[] = []
  if (attached.length) {
    const box = union(attached.map((e) => e.bbox))
    commands.push({
      command_id: cmdId(),
      cmd: 'annotate',
      kind: 'circle',
      target: box,
      severity: 'mistake',
      mark_id: aiId(),
      note: { id: aiId(), text: wrapText('Burada işaret hatası var: −5x yerine +5x yazılmış.', NOTE_WRAP_CHARS), at: { x: box.x + box.width + 60, y: box.y - 10 } },
      arrow_id: aiId(),
    })
  } else {
    const [q1] = await findPhrase(2, 'x^2 − 5x + 6 = 0')
    if (q1) {
      commands.push({ command_id: cmdId(), cmd: 'pan_to', rect: { x: -20, y: q1.y - 150, width: 1120, height: 400 } })
      commands.push({
        command_id: cmdId(),
        cmd: 'annotate',
        kind: 'underline',
        target: q1,
        severity: 'unverified',
        mark_id: aiId(),
        note: { id: aiId(), text: wrapText('Çözümünü bu sorunun yanına yazıp seç, sonra tekrar sor.', NOTE_WRAP_CHARS), at: { x: marginX(2), y: q1.y - 20 } },
        arrow_id: aiId(),
      })
    }
  }
  return {
    tool: ['verify_steps', 'Adımlar kontrol ediliyor…'],
    commands,
    text: attached.length
      ? 'Okuduğum: “x^2 + 5x + 6 = 0”. Doğrulayıcıya göre ilk satırda işaret hatası var; kırmızıyla işaretledim. Cevabı söylemeden önce: −5x\'in işaretine bir daha bak.'
      : 'Kontrol edebilmem için çözümünü tuvale yazıp seçmen ya da yanına soru kutusu açman gerekiyor. Soru 1\'in altını çizdim [[p:2]].',
  }
}

async function diagramScript(): Promise<Script> {
  return {
    tool: ['draw_diagram', 'Şema çiziliyor…'],
    commands: [
      { command_id: cmdId(), cmd: 'pan_to', rect: { x: 560, y: 0, width: 760, height: 900 } },
      {
        command_id: cmdId(),
        cmd: 'draw_diagram',
        id: aiId(),
        at: { x: marginX(1), y: 300 },
        mermaid:
          'flowchart TD\n  A["A v = λ v"] --> B["(A − λI) v = 0"]\n  B --> C["det(A − λI) = 0"]\n  C --> D["Özdeğerler: λ1, λ2"]',
      },
    ],
    text: 'Karakteristik denkleme giden yolu şema olarak sayfanın yanına çizdim [[p:1]].',
  }
}

function eraseScript(): Script {
  const ids = drawnIds.splice(0)
  return {
    tool: ['erase', 'Siliniyor…'],
    commands: ids.length ? [{ command_id: cmdId(), cmd: 'erase', ids }] : [],
    text: ids.length ? 'Çizdiklerimi sildim.' : 'Silinecek bir çizimim yok.',
  }
}

function genericScript(req: ChatRequest): Script {
  const pages = req.visible_pages.length ? req.visible_pages.map((n) => `[[p:${n}]]`).join(' ') : 'yok'
  return {
    tool: ['get_page_text', 'Sayfa okunuyor…'],
    commands: [],
    text:
      `Bu bir deneme yanıtı. Sorduğun: “${req.message}”. Şu an görünen sayfalar: ${pages}. ` +
      (req.selected_element_ids?.length ? `Seçili ${req.selected_element_ids.length} öğeyi de gördüm. ` : '') +
      'Çizim denemek için “özdeğer nedir?”, “kontrol et”, “şema çiz”, “beni test et” ya da “temizle” yaz.',
  }
}

// ---------------------------------------------------------------- quiz

const quizKeys: Record<string, Record<string, string>> = {}

function quizScript(): Script {
  const quiz_id = `mock-quiz-${Math.random().toString(36).slice(2, 8)}`
  quizKeys[quiz_id] = { q1: 'det(A − λI) = 0', q2: '2', q3: '0' }
  return {
    tool: ['make_quiz', 'Quiz hazırlanıyor'],
    commands: [
      {
        command_id: cmdId(),
        cmd: 'quiz',
        quiz: {
          quiz_id,
          questions: [
            {
              question_id: 'q1',
              kind: 'multiple_choice',
              prompt: 'Bir $\\lambda$ sayısının $A$ matrisinin özdeğeri olması için hangisi sağlanmalı?',
              choices: ['det(A) = λ', 'det(A − λI) = 0', 'A + λI = 0', 'tr(A) = λ'],
              page_refs: [1],
            },
            {
              question_id: 'q2',
              kind: 'short_answer',
              prompt: '$x^2 - 5x + 6 = 0$ denkleminin küçük kökü kaçtır?',
              page_refs: [2],
            },
            {
              question_id: 'q3',
              kind: 'multiple_choice',
              prompt: 'Özdeğerlerinden biri 0 olan bir matrisin determinantı nedir?',
              choices: ['0', '1', 'Özdeğerlerin toplamı', 'Bilinemez'],
              page_refs: [1],
            },
          ],
        },
      },
    ],
    text: 'Sayfalardan üç kısa soru hazırladım, test kartını yanına koydum. Cevaplarını gönderince birlikte bakalım.',
  }
}

export function mockLearnerModel(): LearnerModel {
  const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString()
  return {
    topics: [
      {
        topic_id: 't1', name: 'Özdeğer tanımı', page_refs: [1], p_mastery: 0.22, n_obs: 3,
        evidence: [
          { id: 'e1', kind: 'quiz', correct: false, note: 'quiz (recall): Bir λ sayısının özdeğer olması için… | answered "tr(A) = λ"', ts: ago(4) },
          { id: 'e2', kind: 'check', correct: false, note: 'satır 2: (A − λI)v = 0 yerine det(A) = λ yazıldı', ts: ago(18) },
          { id: 'e3', kind: 'quiz', correct: true, note: 'quiz (recall): Özdeğerlerinden biri 0 olan matrisin determinantı', ts: ago(25) },
        ],
        hypotheses: [
          { id: 'h1', text: 'det(A − λI) = 0 koşulunu det(A) = λ ile karıştırıyor', prob: 0.65, status: 'open' },
          { id: 'h2', text: 'Dikkatsizlik: tanımı biliyor, yazarken kaydı', prob: 0.35, status: 'open' },
        ],
      },
      {
        topic_id: 't2', name: 'İkinci dereceden denklemler', page_refs: [2], p_mastery: 0.55, n_obs: 2,
        evidence: [
          { id: 'e4', kind: 'quiz', correct: false, note: 'quiz (apply): x² − 5x + 6 = 0 küçük kök | answered "3"', ts: ago(4) },
          { id: 'e5', kind: 'check', correct: true, note: 'Soru 1 çözümü doğrulandı', ts: ago(30) },
        ],
        hypotheses: [],
      },
      {
        topic_id: 't3', name: 'Determinant ve özdeğerler', page_refs: [1, 4], p_mastery: 0.81, n_obs: 2,
        evidence: [{ id: 'e6', kind: 'quiz', correct: true, note: 'quiz (transfer): det(A) = λ₁λ₂', ts: ago(4) }],
        hypotheses: [],
      },
    ],
  }
}

export async function mockGradeQuiz(quizId: string, body: QuizAnswers): Promise<QuizResult> {
  await wait(700)
  const key = quizKeys[quizId]
  if (!key) throw new ApiError(404, 'Quiz not found')
  const norm = (x: string) => x.replace(/\s+/g, '').toLocaleLowerCase('tr-TR')
  const results = body.answers.map((a, i) => {
    const correct = norm(a.answer) === norm(key[a.question_id] ?? '')
    return {
      question_id: a.question_id,
      attempt_id: `mock-att-${i}`,
      correct,
      feedback: correct ? 'Doğru.' : 'Tam değil. İlgili kısma tekrar bak.',
      page_refs: a.question_id === 'q2' ? [2] : [1],
    }
  })
  const wrong = results.filter((r) => !r.correct)
  // like the real backend: hints on wrong answers are handwritten beside the card, one under the other
  const card = body.card
  let y = card?.y ?? 0
  const hint: Record<string, string> = {
    q1: '1) Tanıma dön: Av = λv ve v sıfır değilken det(A − λI) ne olmalı?',
    q2: '2) Çarpanlara ayır: hangi iki sayının çarpımı 6, toplamı 5?',
    q3: '3) det(A) özdeğerlerin çarpımıdır. Biri 0 ise?',
  }
  const notes: UICommand[] = card
    ? wrong.map((r) => {
        const text = wrapText(hint[r.question_id] ?? 'Bu soruya bir daha bak.', NOTE_WRAP_CHARS)
        const at = { x: card.x + card.width + 24, y }
        y += text.split('\n').length * 26 + 16
        return { command_id: cmdId(), cmd: 'write_text', id: aiId(), at, text, size: 'm', color: 'red' } as UICommand
      })
    : []
  void playScript(`mock-turn-${++turnCounter}`, 'quiz', {
    tool: ['write_text', 'Testin yanına not yazılıyor'],
    commands: notes,
    text: wrong.length
      ? `${results.length - wrong.length}/${results.length} doğru. İpuçlarını testin yanına yazdım [[p:1]].`
      : 'Hepsi doğru, eline sağlık. İstersen bir sonraki konuya geçelim [[p:2]].',
  })
  return { results }
}

async function pickScript(req: ChatRequest): Promise<Script> {
  const q = req.message.toLocaleLowerCase('tr-TR')
  if (q.includes('test') || q.includes('quiz') || q.includes('sına')) return quizScript()
  if (q.includes('temizle') || q.includes('sil')) return eraseScript()
  if (q.includes('şema') || q.includes('diyagram')) return diagramScript()
  if (q.includes('kontrol')) return checkScript(req)
  if (q.includes('özdeğer') || q.includes('ozdeger')) return eigenvalueScript()
  return genericScript(req)
}

async function playTurn(turn_id: string, req: ChatRequest) {
  const started = Date.now()
  const script = await pickScript(req)
  await playScript(turn_id, 'chat', script)
  dispatch('decision', {
    entry: {
      id: cmdId(),
      ts: new Date().toISOString(),
      trigger: 'chat',
      chosen: 'tutor_turn',
      rationale: 'Öğrenci soru sordu.',
      tools_called: [script.tool[0], ...script.commands.map((c) => c.cmd)],
      latency_ms: Date.now() - started,
    },
  })
}

async function playScript(turn_id: string, cause: 'chat' | 'proactive' | 'offer' | 'quiz', script: Script) {
  await wait(250)
  dispatch('turn_start', { turn_id, cause })
  const [tool, label] = script.tool
  dispatch('tool_status', { turn_id, tool, status: 'started', label })
  await wait(600)
  dispatch('tool_status', { turn_id, tool, status: 'done', label })
  for (const command of script.commands) dispatch('ui', { turn_id, command })
  for (const w of script.text.split(/(?<= )/)) {
    dispatch('text_delta', { turn_id, text: w })
    await wait(35)
  }
  dispatch('done', { turn_id })
}

export function mockPostChat(req: ChatRequest): Promise<TurnAccepted> {
  const turn_id = `mock-turn-${++turnCounter}`
  void playTurn(turn_id, req)
  return Promise.resolve({ turn_id })
}

// ---------------------------------------------------------------- proactive events

const COOLDOWN_MS = 20_000 // the real backend uses 60 s (I4); shorter here so it can be tried
let cooldownMs = COOLDOWN_MS
const lastOfferAt: Record<number, number> = {}
let lastStepInAt = 0
const offers: Record<string, { page: number; at: { x: number; y: number } }> = {}

function decide(trigger: string, chosen: string, rationale: string, confidence: number) {
  const entry: DecisionLogEntry = {
    id: cmdId(),
    ts: new Date().toISOString(),
    trigger,
    options: ['stay_silent', 'offer_help_softly', 'step_in_now'],
    chosen,
    confidence,
    rationale,
    latency_ms: 40 + Math.round(Math.random() * 60),
  }
  dispatch('decision', { entry })
}

function offerFor(page: number, viewport: Rect) {
  const p = useMetis.getState().document?.pages.find((x) => x.n === page)
  const top = p ? Math.max(p.canvas_y + 40, Math.min(viewport.y + 120, p.canvas_y + p.height - 200)) : viewport.y + 120
  const offer_id = `offer-${Math.random().toString(36).slice(2, 8)}`
  const at = { x: marginX(page), y: top }
  offers[offer_id] = { page, at }
  const command: UICommand = {
    command_id: cmdId(),
    cmd: 'offer',
    offer_id,
    id: aiId(),
    text: 'Bu sayfada bir süredir kaldın. Takıldığın bir yer mi var? Bakayım mı?',
    at,
  }
  dispatch('ui', { turn_id: `mock-offer-${offer_id}`, command })
}

/** Accepted offer: the question goes on the board where the offer was, with room below to answer. */
function quickQuestionScript(at: { x: number; y: number }): Script {
  return {
    tool: ['write_text', 'Soru yazılıyor…'],
    commands: [
      {
        command_id: cmdId(),
        cmd: 'write_text',
        id: aiId(),
        at,
        text: wrapText('Soru: Bir matrisin özdeğerlerinden biri 0 ise determinantı ne olur? Neden?', NOTE_WRAP_CHARS),
        size: 'm',
        color: 'blue',
      },
    ],
    text: 'Sayfanın kenarına kısa bir soru yazdım [[p:1]]. Cevabını hemen altına yaz, sonra birlikte bakalım.',
  }
}

async function explainScript(page: number): Promise<Script> {
  if (page === 1) return eigenvalueScript()
  return {
    tool: ['get_page_text', 'Sayfa okunuyor…'],
    commands: [],
    text: `Bu sayfada [[p:${page}]] alıştırmalar var. Soru 1 ile başla: önce karakteristik denklemi yaz, sonra çözümünü sayfanın yanına yaz; bitirince ben kontrol ederim.`,
  }
}

function stepInScript(bbox: Rect): Script {
  return {
    tool: ['verify_steps', 'Yazdıkların kontrol ediliyor…'],
    commands: [
      {
        command_id: cmdId(),
        cmd: 'annotate',
        kind: 'box',
        target: { x: bbox.x - 8, y: bbox.y - 8, width: bbox.width + 16, height: bbox.height + 16 },
        severity: 'unverified',
        mark_id: aiId(),
        note: { id: aiId(), text: wrapText('Bu adımları okuyamadım, bir daha bakar mısın?', NOTE_WRAP_CHARS), at: { x: bbox.x + bbox.width + 60, y: bbox.y } },
        arrow_id: aiId(),
      },
    ],
    text: 'Yazmayı bitirdiğini gördüm ve çözümüne baktım. Deneme modunda gerçek doğrulayıcı yok, o yüzden turuncu ile “doğrulanmadı” diye işaretledim. Gerçek sunucuda her satır SymPy ile kontrol edilir.',
  }
}

export async function mockPostEvent(event: MetisEvent): Promise<EventAccepted> {
  const now = Date.now()
  switch (event.type) {
    case 'page_dwell': {
      const since = now - (lastOfferAt[event.page] ?? 0)
      if (since < cooldownMs) {
        decide('page_dwell', 'stay_silent', `Sayfa ${event.page} için bekleme süresi dolmadı (${Math.round(since / 1000)} sn).`, 0.9)
        break
      }
      lastOfferAt[event.page] = now
      decide('page_dwell', 'offer_help_softly', `Sayfa ${event.page}'de ${Math.round(event.seconds)} sn kaldı, yazı yok: nazikçe yardım öner.`, 0.72)
      offerFor(event.page, event.viewport)
      break
    }
    case 'handwriting_block_done': {
      if (now - lastStepInAt < COOLDOWN_MS) {
        decide('handwriting_block_done', 'stay_silent', 'Az önce müdahale edildi.', 0.8)
        break
      }
      lastStepInAt = now
      decide('handwriting_block_done', 'step_in_now', `${event.element_ids.length} çizgilik bir blok bitti: kontrol et.`, 0.81)
      void playScript(`mock-turn-${++turnCounter}`, 'proactive', stepInScript(event.bbox))
      break
    }
    case 'offer_accepted': {
      const offer = offers[event.offer_id]
      const page = offer?.page ?? event.visible_pages[0] ?? 1
      cooldownMs = COOLDOWN_MS
      lastOfferAt[page] = now + 2 * COOLDOWN_MS // they are reading the answer: don't offer again soon
      decide('offer_accepted', 'ask_quick_check_question', 'Öğrenci öneriyi kabul etti: kısa bir kontrol sorusu.', 1)
      void playScript(`mock-turn-${++turnCounter}`, 'offer', offer ? quickQuestionScript(offer.at) : await explainScript(page))
      break
    }
    case 'offer_dismissed':
      cooldownMs *= 2 // I4: a dismissed offer doubles the cooldown
      decide('offer_dismissed', 'stay_silent', `Öneri reddedildi, bekleme süresi ${cooldownMs / 1000} sn.`, 1)
      break
  }
  return { accepted: true }
}
