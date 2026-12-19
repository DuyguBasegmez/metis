import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './theme.css'

import './i18n'
import App from './App.tsx'

// Load the math symbols of the hand font up front: text typed or drawn later is measured with them.
void document.fonts.load('16px Excalifont', '√≠≤≥²∞Ω→∈').catch(() => {})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
