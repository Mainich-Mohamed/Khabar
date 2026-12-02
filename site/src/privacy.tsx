import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { PrivacyPage } from './components/PrivacyPage'
import { LanguageProvider } from './i18n/LanguageProvider'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LanguageProvider>
      <PrivacyPage />
    </LanguageProvider>
  </StrictMode>,
)
