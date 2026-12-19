import { useTranslation } from 'react-i18next'

/**
 * The sign-in page's illustration: Metis in one loop of what it does. A textbook page appears,
 * a line is highlighted, the student's handwritten solution writes itself, the Verifier
 * confirms it and Metis leaves a note in the margin. Pure SVG + CSS (auth/landing.css),
 * decorative only (aria-hidden): nothing here is needed to sign in.
 */
export function HeroScene() {
  const { t } = useTranslation()
  return (
    <div className="hero-scene" aria-hidden>
      <svg viewBox="0 0 560 560" className="hero-svg">
        <defs>
          <pattern id="hero-dots" width="22" height="22" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.2" fill="rgb(255 255 255 / 0.12)" />
          </pattern>
        </defs>
        <rect width="560" height="560" fill="url(#hero-dots)" />

        <g className="hs-page">
          <rect x="70" y="48" width="380" height="464" rx="14" className="hs-sheet" />
          <rect x="102" y="84" width="150" height="12" rx="6" className="hs-title" />

          {[
            [118, 300],
            [140, 316],
            [162, 270],
            [184, 308],
            [206, 230],
          ].map(([y, w], i) => (
            <rect
              key={y}
              x="102"
              y={y}
              width={w}
              height="8"
              rx="4"
              className="hs-line"
              style={{ animationDelay: `${0.5 + i * 0.12}s` }}
            />
          ))}

          <rect x="98" y="155" width="278" height="22" rx="4" className="hs-highlight" />

          <line x1="102" y1="238" x2="418" y2="238" className="hs-rule" />

          <text x="108" y="290" className="hs-hand hs-eq hs-eq1">
            2x + 3 = 11
          </text>
          <text x="108" y="344" className="hs-hand hs-eq hs-eq2">
            2x = 8
          </text>
          <text x="108" y="398" className="hs-hand hs-eq hs-eq3">
            x = 4
          </text>

          <path
            className="hs-circle"
            d="M98 372 C 120 356, 196 354, 214 374 C 228 392, 196 414, 150 412 C 110 410, 90 396, 100 378"
          />
          <path className="hs-check" d="M232 384 l12 14 l26 -34" />

          <g className="hs-chip">
            <rect x="102" y="438" width="168" height="30" rx="15" />
            <circle cx="122" cy="453" r="6" />
            <text x="136" y="458">
              {t('landing.scene.verified')}
            </text>
          </g>
        </g>

        <g className="hs-note">
          <path className="hs-arrow" d="M352 350 C 344 364, 318 374, 286 376" />
          <path className="hs-arrow" d="M298 366 l-12 10 l14 6" />
          <text x="300" y="314" className="hs-hand hs-note-text">
            {t('landing.scene.note_1')}
          </text>
          <text x="300" y="340" className="hs-hand hs-note-text">
            {t('landing.scene.note_2')}
          </text>
        </g>
      </svg>
    </div>
  )
}
