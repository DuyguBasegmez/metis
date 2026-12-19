import { IS_MOCK } from '../config'
import { dispatch, STREAM_EVENT_NAMES } from './dispatcher'

let source: EventSource | null = null

/** Opens the long-lived stream for a document. In mock mode the mock backend dispatches directly. */
export function connectStream(docId: string): void {
  if (IS_MOCK || source) return
  source = new EventSource(`/api/stream?doc_id=${encodeURIComponent(docId)}`)
  for (const name of STREAM_EVENT_NAMES) {
    source.addEventListener(name, (ev) => {
      try {
        dispatch(name, JSON.parse((ev as MessageEvent).data))
      } catch (err) {
        console.error('[metis] bad stream event', name, err)
      }
    })
  }
  // EventSource reconnects by itself; nothing else to do on error.
}

/** Stops the stream (signed out or session expired), so it does not keep retrying with a 401. */
export function disconnectStream(): void {
  source?.close()
  source = null
}
