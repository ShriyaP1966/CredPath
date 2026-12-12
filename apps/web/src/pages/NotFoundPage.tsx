import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

export function NotFoundPage() {
  const { t } = useTranslation();

  return (
    <article className="mx-auto max-w-3xl py-10 sm:py-14">
      <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
        {t('notFound.title')}
      </h1>
      <p className="mt-4 text-lg text-ink-muted">{t('notFound.body')}</p>
      <p className="mt-6">
        <Link to="/" className="font-medium text-brand underline underline-offset-4">
          {t('notFound.backHome')}
        </Link>
      </p>
    </article>
  );
}
