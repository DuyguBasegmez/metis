import type { ChatRequest, TurnAccepted } from '../contracts'
import { dispatch } from './dispatcher'

// Stands in for B's agent in ?mock mode: accepts a chat like POST /api/chat and plays a
// scripted turn on the "stream". Replies are canned; they only exercise the UI.

let turnCounter = 0
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

function cannedAnswer(req: ChatRequest): string {
  const q = req.message.toLocaleLowerCase('tr-TR')
  if (q.includes('özdeğer') || q.includes('ozdeger')) {
    return (
      'Özdeğer, bir vektörün A dönüşümü altında ne kadar uzadığını ya da kısaldığını gösterir [[p:1]]. ' +
      'Örnek 1\'de karakteristik denklem λ^2 − 4λ + 3 = 0 çıkıyor, yani özdeğerler 1 ve 3. ' +
      'İstersen Soru 2 ile aynı yöntemi deneyelim [[p:2]].'
    )
  }
  const pages = req.visible_pages.length ? req.visible_pages.map((n) => `[[p:${n}]]`).join(' ') : 'yok'
  return (
    `Bu bir deneme yanıtı. Sorduğun: “${req.message}”. ` +
    `Şu an görünen sayfalar: ${pages}. ` +
    (req.selected_element_ids?.length ? `Seçili ${req.selected_element_ids.length} öğeyi de gördüm. ` : '') +
    'Gerçek yanıtlar ajan hazır olduğunda gelecek.'
  )
}

async function playTurn(turn_id: string, req: ChatRequest) {
  await wait(250)
  dispatch('turn_start', { turn_id, cause: 'chat' })
  dispatch('tool_status', { turn_id, tool: 'get_page_text', status: 'started', label: 'Sayfa okunuyor…' })
  await wait(700)
  dispatch('tool_status', { turn_id, tool: 'get_page_text', status: 'done', label: 'Sayfa okundu' })
  const words = cannedAnswer(req).split(/(?<= )/)
  for (const w of words) {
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
