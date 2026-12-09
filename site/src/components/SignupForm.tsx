import { useRef, useState, type FormEvent } from 'react'
import { useLanguage } from '../i18n/LanguageProvider'
import { strings } from '../i18n/strings'
import { signup, type BriefLang, type SignupFailure } from '../lib/signup'

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

type FormError = SignupFailure | 'verification_failed_again'

function WarningIcon() {
  return (
    <svg viewBox="0 0 24 24" className="mt-0.5 size-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9" /><path d="M12 7.5v5.5" /><path d="M12 16.5h.01" />
    </svg>
  )
}

/** `id` keeps label/field ids unique: the form appears twice on the page (hero and final section).
 *  `tone="onBand"`: the form sits on the solid brand-green panel, where brand-coloured parts would vanish */
export function SignupForm({ id, tone = 'default' }: { id: string; tone?: 'default' | 'onBand' }) {
  const onBand = tone === 'onBand'
  const { lang } = useLanguage()
  const t = strings[lang].form
  const [email, setEmail] = useState('')
  const [briefLang, setBriefLang] = useState<BriefLang>('en')
  const [status, setStatus] = useState<'idle' | 'sending' | 'retrying' | 'done'>('idle')
  const [error, setError] = useState<FormError | null>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const honeypotRef = useRef<HTMLInputElement>(null)
  const honeypotFails = useRef(0)
  const busy = status === 'sending' || status === 'retrying'

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    if (!EMAIL_RE.test(email.trim())) {
      setError('invalid')
      emailRef.current?.focus()
      return
    }
    setError(null)
    setStatus('sending')
    const result = await signup(email.trim(), briefLang, honeypotRef.current?.value ?? '', () => setStatus('retrying'))
    if (result.ok) {
      setStatus('done')
      return
    }
    setStatus('idle')
    if (result.reason === 'verification_failed') {
      if (honeypotRef.current) honeypotRef.current.value = ''
      honeypotFails.current += 1
      setError(honeypotFails.current > 1 ? 'verification_failed_again' : 'verification_failed')
      return
    }
    setError(result.reason)
    if (result.reason === 'invalid') emailRef.current?.focus()
  }

  if (status === 'done') {
    return (
      <div role="status" className="max-w-md rounded-2xl border border-rule bg-paper p-5">
        <p className="text-lg font-semibold">{t.successTitle}</p>
        <p className="mt-1 text-muted">{t.successBody}</p>
        <p className="mt-2 text-muted">{t.sentTo} <bdi dir="ltr" className="font-medium text-ink">{email.trim()}</bdi></p>
        <p className="mt-2 text-sm text-muted">{t.successNewest}</p>
        <button type="button" onClick={() => setStatus('idle')}
          className="mt-3 text-sm font-medium text-brand underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-brand">
          {t.changeEmail}
        </button>
      </div>
    )
  }

  const fieldError = error === 'invalid'
  return (
    <form noValidate onSubmit={onSubmit} className="max-w-md space-y-4">
      <div>
        <label htmlFor={`${id}-email`} className="text-sm font-medium">{t.emailLabel}</label>
        <input
          ref={emailRef} id={`${id}-email`} name="email" type="email" inputMode="email" autoComplete="email" dir="ltr"
          placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)}
          aria-invalid={fieldError} aria-describedby={fieldError ? `${id}-error` : undefined}
          className="mt-1.5 block h-12 w-full rounded-xl border border-rule bg-paper px-4 text-base
            placeholder:text-muted/60 focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30
            aria-[invalid=true]:border-danger"
        />
        {fieldError && <p id={`${id}-error`} role="alert" className={`mt-1.5 text-sm ${onBand ? 'font-medium text-ink' : 'text-danger'}`}>{t.errors.invalid}</p>}
      </div>

      <fieldset aria-describedby={briefLang === 'ar' ? `${id}-ar-note` : undefined}>
        <legend className="text-sm font-medium">{t.briefLangLabel}</legend>
        <div className="mt-1.5 flex gap-2">
          {(['en', 'ar'] as const).map((code) => (
            <label key={code} className={`flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border px-4 ${onBand
              ? 'border-ink/30 has-[:checked]:border-ink has-[:checked]:bg-ink/10'
              : 'border-rule has-[:checked]:border-brand has-[:checked]:bg-brand/5'}`}>
              <input type="radio" name="briefLang" value={code} checked={briefLang === code}
                onChange={() => setBriefLang(code)} className="accent-brand" />
              <span lang={code}>{code === 'en' ? 'English' : 'العربية'}</span>
            </label>
          ))}
        </div>
        {/* On the green band the muted grey would be too faint, as for the errors below */}
        {briefLang === 'ar' && <p id={`${id}-ar-note`} className={`mt-2 text-sm ${onBand ? 'text-ink' : 'text-muted'}`}>{t.arabicNote}</p>}
      </fieldset>

      {/* Honeypot: hidden from people; a neutral name so autofill is less likely to fill it */}
      <input ref={honeypotRef} type="text" name="kh_ref_b" tabIndex={-1} autoComplete="off" aria-hidden="true"
        className="absolute -start-[9999px]" />

      <button type="submit" aria-disabled={busy}
        className={`inline-flex h-12 items-center justify-center gap-2 rounded-xl px-6 font-medium
          transition hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 aria-disabled:opacity-70 ${onBand
            ? 'bg-ink text-paper focus-visible:outline-ink'
            : 'bg-brand text-on-brand focus-visible:outline-brand'}`}>
        {busy && <span aria-hidden="true" className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
        {busy ? t.sending : t.submit}
      </button>

      <p aria-live="polite" className="text-sm text-muted empty:hidden">{status === 'retrying' ? t.retrying : ''}</p>

      {error && !fieldError && (
        <div role="alert" className={`flex gap-2 rounded-xl border p-3 text-sm ${onBand
          ? 'border-ink/40 bg-ink/10 font-medium text-ink'
          : 'border-danger/40 bg-danger/10 text-danger'}`}>
          <WarningIcon />
          <p>{t.errors[error]}</p>
        </div>
      )}
    </form>
  )
}
