import { Link } from 'react-router-dom';
import { t } from '../i18n/i18n';

/** Shown wherever a seller runs out of credits. */
export function BuyCreditsLink() {
  return (
    <Link to="/credits" className="font-medium text-brand-700 underline">
      {t('Buy credits')}
    </Link>
  );
}
