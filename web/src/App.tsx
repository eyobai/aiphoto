import { QueryClientProvider } from '@tanstack/react-query';
import { Route, Routes } from 'react-router-dom';
import { LanguageProvider } from './i18n/LanguageProvider';
import { BatchPage } from './pages/BatchPage';
import { BrandPage } from './pages/BrandPage';
import { CreditsPage } from './pages/CreditsPage';
import { CutoutPage } from './pages/CutoutPage';
import { EditorPage } from './pages/EditorPage';
import { ExportPage } from './pages/ExportPage';
import { HomePage } from './pages/HomePage';
import { PaymentReturnPage } from './pages/PaymentReturnPage';
import { TemplatesPage } from './pages/TemplatesPage';
import { VideoPage } from './pages/VideoPage';
import { queryClient } from './queryClient';

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/cutout" element={<CutoutPage />} />
          <Route path="/editor" element={<EditorPage />} />
          <Route path="/export" element={<ExportPage />} />
          <Route path="/templates" element={<TemplatesPage />} />
          <Route path="/batch" element={<BatchPage />} />
          <Route path="/brand" element={<BrandPage />} />
          <Route path="/video" element={<VideoPage />} />
          <Route path="/credits" element={<CreditsPage />} />
          <Route path="/payments/return" element={<PaymentReturnPage />} />
          <Route path="*" element={<HomePage />} />
        </Routes>
      </LanguageProvider>
    </QueryClientProvider>
  );
}
