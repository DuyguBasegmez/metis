import { useTranslation } from 'react-i18next'
import { sceneToPane, useCamera } from '../canvas/camera'
import { acceptOffer, dismissOffer, useOffers } from './offers'

/** Offers pinned to their canvas position, sized with the zoom so they read as part of the page. */
export function OfferLayer() {
  const { t } = useTranslation()
  const cam = useCamera()
  const offers = useOffers((s) => s.offers)
  const scale = Math.min(1.4, Math.max(0.75, cam.zoom))
  return (
    <div className="offer-layer">
      {offers.map((o) => {
        const p = sceneToPane(o.at, cam)
        return (
          <div
            key={o.offer_id}
            className="offer"
            role="dialog"
            aria-label={t('offer.title')}
            style={{ left: p.x, top: p.y, transform: `scale(${scale})` }}
          >
            <p className="offer-text">{o.text}</p>
            <div className="offer-actions">
              <button className="offer-accept" onClick={() => acceptOffer(o)}>
                {t('offer.accept')}
              </button>
              <button className="offer-dismiss" onClick={() => dismissOffer(o)}>
                {t('offer.dismiss')}
              </button>
            </div>
          </div>
        )
      })}
    </div>
  )
}
