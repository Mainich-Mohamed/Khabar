import { useLanguage } from '../i18n/LanguageProvider'
import { strings } from '../i18n/strings'
import { Footer } from './Footer'
import { LanguageSwitch } from './LanguageSwitch'
import { NuqtaMark } from './NuqtaMark'

export function PrivacyPage() {
  const { lang } = useLanguage()
  const t = strings[lang].privacy

  return (
    <>
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 pt-6">
        <a
          href="/"
          className="flex items-center gap-2 rounded-full text-sm text-muted hover:text-ink
            focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand"
        >
          <NuqtaMark className="size-10" />
          {t.back}
        </a>
        <LanguageSwitch />
      </header>

      <main className="mx-auto max-w-3xl px-4 py-16">
        <h1 className={`text-4xl font-semibold ${lang === 'ar' ? 'leading-snug' : 'tracking-tight'}`}>{t.title}</h1>
        <p className="mt-2 text-sm text-muted">{t.updated}</p>
        <p className="mt-8 text-lg leading-relaxed rtl:text-xl">{t.intro}</p>

        {t.sections.map((section) => (
          <section key={section.title} className="mt-10">
            <h2 className="text-xl font-semibold rtl:text-2xl">{section.title}</h2>
            <p className="mt-3 max-w-[65ch] leading-relaxed text-muted rtl:text-lg">{section.body}</p>
          </section>
        ))}
      </main>

      <Footer />
    </>
  )
}
