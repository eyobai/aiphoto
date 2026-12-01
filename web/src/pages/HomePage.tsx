import { useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Shell } from '../components/Shell';
import { t } from '../i18n/i18n';
import { session } from '../state/session';

const ACCEPT = 'image/jpeg,image/png,image/webp,image/heic,image/heif';

export function HomePage() {
  const navigate = useNavigate();
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);

  const onFile = (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    session.start(file);
    navigate('/cutout');
  };

  return (
    <Shell>
      <section className="flex flex-1 flex-col items-center justify-center gap-6 py-10 text-center">
        <div className="grid size-28 place-items-center rounded-3xl bg-white text-6xl shadow-sm">📸</div>
        <h1 className="text-2xl font-semibold text-balance">
          {t('Take a photo of your product. We make it look professional.')}
        </h1>
        <p className="text-black/60 text-balance">
          {t(
            'Clean background, AI scenes, Amharic text, ready for Telegram, TikTok, Instagram and Facebook.',
          )}
        </p>
      </section>
      <div className="flex flex-col gap-3">
        <button
          type="button"
          className="h-14 rounded-2xl bg-brand-500 text-lg font-medium text-white active:bg-brand-600"
          onClick={() => camera.current?.click()}
        >
          {t('Take photo')}
        </button>
        <button
          type="button"
          className="h-14 rounded-2xl border border-black/15 bg-white text-lg font-medium"
          onClick={() => gallery.current?.click()}
        >
          {t('Choose from gallery')}
        </button>
        {/* capture opens the camera directly on phones; desktop browsers show a file picker. */}
        <input
          ref={camera}
          type="file"
          accept={ACCEPT}
          capture="environment"
          hidden
          onChange={(e) => onFile(e.target.files)}
          data-testid="camera-input"
        />
        <input
          ref={gallery}
          type="file"
          accept={ACCEPT}
          hidden
          onChange={(e) => onFile(e.target.files)}
          data-testid="gallery-input"
        />
      </div>
    </Shell>
  );
}
