import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

// Inter, self-hosted: same look on every machine, no request to a font service
import '@fontsource-variable/inter'

import { App } from './app/App'
import './index.css'

const rootElement = document.getElementById('root')
if (!rootElement) {
  throw new Error('Root element #root not found in index.html')
}

createRoot(rootElement).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
