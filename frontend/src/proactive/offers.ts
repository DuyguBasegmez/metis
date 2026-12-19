import { create } from 'zustand'
import type { OfferCommand } from '../contracts'
import { useThreads } from '../ask/threads'
import { onSideCommand } from '../commands/player'
import { onUICommand } from '../stream/dispatcher'
import { send } from './watchers'

// Offers: Metis asks before helping ("Takıldın mı? Bakayım mı?"). Shown as a hand-written
// note in the margin with accept / dismiss (SCOPE-v2.md 3, 4.4, 4.5).

export type Offer = OfferCommand & { shown_at: number }

type OffersState = {
  offers: Offer[]
  remove: (offer_id: string) => void
}

export const useOffers = create<OffersState>((set) => ({
  offers: [],
  remove: (offer_id) => set((s) => ({ offers: s.offers.filter((o) => o.offer_id !== offer_id) })),
}))

/** Accept: open a box where the offer was; the backend starts a turn with cause "offer". */
export function acceptOffer(offer: Offer) {
  useOffers.getState().remove(offer.offer_id)
  useThreads.getState().openForOffer(offer.at)
  void send({ type: 'offer_accepted', offer_id: offer.offer_id }, false)
}

/** Dismiss: the backend doubles its cooldown (I4). */
export function dismissOffer(offer: Offer) {
  useOffers.getState().remove(offer.offer_id)
  void send({ type: 'offer_dismissed', offer_id: offer.offer_id }, false)
}

let started = false
export function startOffers() {
  if (started) return
  started = true
  onSideCommand((command) => {
    if (command.cmd !== 'offer') return
    // one offer at a time: a new one replaces an unanswered older one
    useOffers.setState({ offers: [{ ...command, shown_at: Date.now() }] })
  })
  // the backend can take an offer back with erase
  onUICommand(({ command }) => {
    if (command.cmd !== 'erase') return
    useOffers.setState((s) => ({ offers: s.offers.filter((o) => !command.ids.includes(o.id)) }))
  })
}
