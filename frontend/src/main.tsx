import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { z } from 'zod'
import { App } from '@/App'
import '@fontsource-variable/fraunces/opsz.css'
import '@fontsource-variable/inter'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@/index.css'

// Zod's JIT compiles validators with `new Function`, which a strict Content Security Policy
// (no 'unsafe-eval') forbids. The interpreted path is fast enough for form validation.
z.config({ jitless: true })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
