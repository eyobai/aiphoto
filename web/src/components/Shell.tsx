import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMe } from '../api/queries';
import { config } from '../config';
import { language, t, tCount } from '../i18n/i18n';
import { useLanguage } from '../i18n/useLanguage';

/** Header (logo, credits, language) and the page below it. */
export function Shell({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  const lang = useLanguage();
  const me = useMe();
  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col">
      <header className="sticky top-0 z-10 flex items-center gap-2 bg-cream/95 px-4 py-3 backdrop-blur">
        <Link to="/" className="flex items-center gap-2 font-semibold">
          <img src="/favicon.svg" alt="" className="size-7" />
          {config.appName}
        </Link>
        <div className="ml-auto flex items-center gap-2">
          {me.data && (
            <Link
              to="/credits"
              className="rounded-full bg-brand-100 px-3 py-1 text-sm text-brand-700"
              title={t('Credits')}
            >
              {me.data.has_pro && '★ '}✦ {tCount(me.data.credits, '{count} credit', '{count} credits')}
            </Link>
          )}
          <button
            type="button"
            className="rounded-full border border-black/10 px-3 py-1 text-sm"
            onClick={() => language.set(lang === 'am' ? 'en' : 'am')}
            aria-label={t('Language')}
          >
            {lang === 'am' ? 'English' : 'አማርኛ'}
          </button>
          {actions}
        </div>
      </header>
      <main className="flex flex-1 flex-col px-4 pb-6">{children}</main>
    </div>
  );
}
