import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

// Apply a requested profile after the previous page has finished autosaving.
try {
  const pendingProfile = sessionStorage.getItem('av.pendingProfile')
  if (pendingProfile !== null) {
    sessionStorage.removeItem('av.pendingProfile')
    localStorage.setItem('artemisview_layout_v1', pendingProfile)
  }
} catch {
  // The terminal can still start when browser storage is unavailable.
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
