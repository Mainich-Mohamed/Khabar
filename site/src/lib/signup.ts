export type BriefLang = 'en' | 'ar'
export type SignupFailure =
  | 'saved_not_sent' | 'invalid' | 'verification_failed' | 'rate_limited_hour' | 'rate_limited_day'
  | 'server' | 'network'
export type SignupResult = { ok: true } | { ok: false; reason: SignupFailure }

const API_URL = (import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '')).replace(/\/$/, '')
const ATTEMPTS = 3
const BACKOFF_MS = [1000, 3000]
const TIMEOUT_MS = 25_000   // a free host waking from sleep can take this long
const RETRYABLE = new Set([500, 502, 503, 504])

async function attempt(body: string): Promise<{ result: SignupResult; retry: boolean }> {
  const fail = (reason: SignupFailure, retry = false) => ({ result: { ok: false as const, reason }, retry })
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS)
  try {
    const res = await fetch(`${API_URL}/signup`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body, signal: controller.signal,
    })
    if (RETRYABLE.has(res.status)) return fail('server', true)
    const data = await res.json().catch(() => ({}))
    if (res.status === 200) return { result: { ok: true }, retry: false }
    if (res.status === 202) return fail('saved_not_sent')
    if (res.status === 429) return fail(data.wait === 'day' ? 'rate_limited_day' : 'rate_limited_hour')
    if (res.status === 400) return fail(data.error === 'verification_failed' ? 'verification_failed' : 'invalid')
    return fail('server')
  } catch {
    return fail('network', true)   // offline, timed out, or blocked by CORS
  } finally {
    clearTimeout(timer)
  }
}

/** Retries only when another try can change the answer: network errors, timeouts and 5xx */
export async function signup(email: string, briefLang: BriefLang, honeypot: string,
                             onRetry?: () => void): Promise<SignupResult> {
  if (!API_URL) return { ok: false, reason: 'network' }
  const body = JSON.stringify({ email, brief_lang: briefLang, hp: honeypot })
  let last = await attempt(body)
  for (let i = 1; i < ATTEMPTS && last.retry; i++) {
    onRetry?.()
    await new Promise((resolve) => setTimeout(resolve, BACKOFF_MS[i - 1]))
    last = await attempt(body)
  }
  return last.result
}
