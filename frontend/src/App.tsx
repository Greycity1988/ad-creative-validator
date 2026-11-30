import React, { useState, useEffect } from 'react';
import { Header } from './components/Header';
import { OverviewHero } from './components/OverviewHero';
import { FileUploader } from './components/FileUploader';
import { MediaSelector } from './components/MediaSelector';
import { ResultDashboard } from './components/ResultDashboard';
import { FeedbackModal } from './components/FeedbackModal';
import { DonationModal } from './components/DonationModal';
import { NoticeModal } from './components/NoticeModal';
import { GuideModal } from './components/GuideModal';
import { LogoModal } from './components/LogoModal';
import { SuiteNavigationDrawer } from './components/SuiteNavigationDrawer';
import { SuiteFooter } from './components/SuiteFooter';
import { SpecReportModal, SpecReportPrefill } from './components/SpecReportModal';
import { ACVLogo } from './components/ACVLogo';
import { useTheme } from './utils/useTheme';
import { UploadedFileItem, ValidationItem, PlatformMetadata } from './types';
import { fetchPlatformsMetadata, validateImages, TOTAL_PLACEMENT_COUNT } from './api/validator';
import { AlertCircle } from 'lucide-react';
import { UploadEntry, classifyCreativePath } from './utils/folderClassifier';
import { ValidationInput } from './utils/clientValidator';
import { Analytics } from '@vercel/analytics/react';
import { track, pageview } from '@vercel/analytics';

export const App: React.FC = () => {
  const [files, setFiles] = useState<UploadedFileItem[]>([]);
  // Default to the 4 core major platforms to prevent result cluttering
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>([
    'naver',
    'kakao',
    'meta',
    'google_ads',
  ]);
  const [platformsMetadata, setPlatformsMetadata] = useState<PlatformMetadata[]>([]);
  const [selectedPlacements, setSelectedPlacements] = useState<Record<string, string[]>>({});
  const [autoMatch, setAutoMatch] = useState<boolean>(true);
  const [autoClassify, setAutoClassify] = useState<boolean>(true);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [results, setResults] = useState<ValidationItem[] | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isFeedbackOpen, setIsFeedbackOpen] = useState<boolean>(false);
  const [isDonationOpen, setIsDonationOpen] = useState<boolean>(false);
  const [isGuideOpen, setIsGuideOpen] = useState<boolean>(false);
  const [isLogoOpen, setIsLogoOpen] = useState<boolean>(false);
  const [isSuiteDrawerOpen, setIsSuiteDrawerOpen] = useState<boolean>(false);
  const [specReport, setSpecReport] = useState<{ open: boolean; prefill: SpecReportPrefill | null }>({
    open: false,
    prefill: null,
  });
  const { theme, toggleTheme } = useTheme();

  // Fetch available platform & placement specs from backend (or static fallback)
  useEffect(() => {
    fetchPlatformsMetadata()
      .then((data) => setPlatformsMetadata(data))
      .catch((err) => console.error('Failed to fetch platforms metadata:', err));
  }, []);

  // Clean up object URLs strictly on unmount
  useEffect(() => {
    return () => {
      files.forEach((item) => {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
      });
    };
  }, []);

  const handleAddFiles = (entries: UploadEntry[]) => {
    // Dropping the same folder twice should not double the list.
    const seen = new Set(files.map((f) => `${f.relativePath}|${f.file.size}|${f.file.lastModified}`));
    const fresh = entries.filter((e) => {
      const key = `${e.relativePath}|${e.file.size}|${e.file.lastModified}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

    const newItems: UploadedFileItem[] = fresh.map(({ file, relativePath }) => {
      const previewUrl = URL.createObjectURL(file);
      const item: UploadedFileItem = {
        id: `${relativePath}-${file.lastModified}-${Math.random().toString(36).slice(2)}`,
        file,
        previewUrl,
        relativePath,
      };

      // Measure dimensions
      const img = new Image();
      img.onload = () => {
        setFiles((current) =>
          current.map((f) =>
            f.id === item.id
              ? { ...f, dimensions: { width: img.naturalWidth, height: img.naturalHeight } }
              : f
          )
        );
      };
      img.src = previewUrl;

      return item;
    });

    setFiles((prev) => [...prev, ...newItems]);
    setErrorMessage(null);
  };

  const handleRemoveFile = (id: string) => {
    const fileToRemove = files.find((f) => f.id === id);
    if (fileToRemove?.previewUrl) {
      URL.revokeObjectURL(fileToRemove.previewUrl);
    }
    setFiles((prev) => prev.filter((f) => f.id !== id));
  };

  const handleClearFiles = () => {
    files.forEach((f) => {
      if (f.previewUrl) URL.revokeObjectURL(f.previewUrl);
    });
    setFiles([]);
    setResults(null);
    setErrorMessage(null);
    if (window.location.pathname !== '/') {
      window.history.replaceState({}, '', '/');
    }
  };

  const handleStartValidation = async () => {
    if (files.length === 0) return;
    const allClassified = autoClassify && files.every((f) => classifyCreativePath(f.relativePath));
    if (selectedPlatforms.length === 0 && !allClassified) return;

    try {
      setIsLoading(true);
      setErrorMessage(null);

      // Track validation metrics for project owner
      try {
        // 1. Virtual pageview: tracks under "Pages" (/validated) completely free on Vercel Hobby plan
        pageview({ route: '/validated', path: '/validated' });
        if (window.location.pathname !== '/validated') {
          window.history.pushState({}, '', '/validated');
        }

        // 2. Custom event: logged if Pro plan is active
        track('Validation Executed', {
          file_count: files.length,
          platform_count: selectedPlatforms.length,
          platforms: selectedPlatforms.slice(0, 8).join(','),
          auto_match: autoMatch ? 'enabled' : 'disabled',
          folder_upload: files.some((f) => f.relativePath.includes('/')) ? 'yes' : 'no',
        });
      } catch {
        // ignore tracking failures
      }

      const inputs: ValidationInput[] = files.map((f) => {
        const c = autoClassify ? classifyCreativePath(f.relativePath) : null;
        return {
          file: f.file,
          id: f.id,
          relativePath: f.relativePath,
          platformIds: c?.platformIds,
          classification: c ? { platform_ids: c.platformIds, source: c.source, matched: c.matched } : undefined,
        };
      });
      setProgress({ done: 0, total: inputs.length });
      const response = await validateImages(
        inputs,
        selectedPlatforms,
        selectedPlacements,
        autoMatch,
        (done, total) => setProgress({ done, total })
      );

      setResults(response.results);

      // Scroll to results section smoothly
      setTimeout(() => {
        const resultsEl = document.getElementById('results-section');
        if (resultsEl) {
          resultsEl.scrollIntoView({ behavior: 'smooth' });
        }
      }, 100);
    } catch (err: unknown) {
      console.error('Validation request failed:', err);
      let message = '검수 처리 중 예기치 못한 오류가 발생했습니다.';
      if (err instanceof Error) {
        message = err.message;
      }
      setErrorMessage(message);
    } finally {
      setIsLoading(false);
      setProgress(null);
    }
  };

  // Map upload ids (and, for older callers, file names) to preview URLs. Ids are unique even when
  // two folders hold files with the same name.
  const filePreviewMap: Record<string, string> = {};
  files.forEach((f) => {
    if (!(f.file.name in filePreviewMap)) filePreviewMap[f.file.name] = f.previewUrl;
    filePreviewMap[f.id] = f.previewUrl;
  });
  const classifiedCount = autoClassify
    ? files.filter((f) => classifyCreativePath(f.relativePath)).length
    : 0;

  const totalPlacementsCount = platformsMetadata.reduce(
    (acc, p) => acc + (p.placements?.length || 0),
    0
  ) || TOTAL_PLACEMENT_COUNT;

  return (
    <div className="min-h-screen monotone-canvas text-slate-900 dark:text-white font-sans antialiased flex flex-col selection:bg-[#A8FF1A]/20 selection:text-[#A8FF1A] transition-colors">
      <Analytics scriptSrc="https://va.vercel-scripts.com/v1/script.js" />
      <Header
        onOpenFeedback={() => setIsFeedbackOpen(true)}
        onOpenDonation={() => setIsDonationOpen(true)}
        onOpenGuide={() => setIsGuideOpen(true)}
        onOpenLogo={() => setIsLogoOpen(true)}
        onOpenSuiteDrawer={() => setIsSuiteDrawerOpen(true)}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-10 space-y-8">
        {/* Scandinavian Metric Hero Banner */}
        <OverviewHero
          files={files}
          selectedPlatformCount={selectedPlatforms.length}
          totalPlatformCount={platformsMetadata.length}
          totalPlacementCount={totalPlacementsCount}
          onScrollToUpload={() => {
            const el = document.getElementById('step-upload');
            el?.scrollIntoView({ behavior: 'smooth' });
          }}
        />

        {/* Step 1: Upload */}
        <div id="step-upload">
          <FileUploader
            files={files}
            onAddFiles={handleAddFiles}
            onRemoveFile={handleRemoveFile}
            onClearFiles={handleClearFiles}
            disabled={isLoading}
            autoClassify={autoClassify}
            onToggleAutoClassify={setAutoClassify}
          />
        </div>

        {/* Step 2: Platform & Placement Selection & Action */}
        <MediaSelector
          selectedPlatforms={selectedPlatforms}
          onChangeSelected={setSelectedPlatforms}
          platformsMetadata={platformsMetadata}
          selectedPlacements={selectedPlacements}
          onChangePlacements={setSelectedPlacements}
          autoMatch={autoMatch}
          onToggleAutoMatch={setAutoMatch}
          onStartValidation={handleStartValidation}
          isLoading={isLoading}
          canValidate={files.length > 0 && (selectedPlatforms.length > 0 || classifiedCount === files.length)}
          fileCount={files.length}
          classifiedCount={classifiedCount}
          progress={progress}
        />

        {/* Error Alert */}
        {errorMessage && (
          <div className="p-5 bg-[#F34238]/10 border border-[#F34238]/30 rounded-2xl flex items-start space-x-3 text-[#F34238] shadow-lg">
            <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5 text-[#F34238]" />
            <div className="text-sm">
              <span className="font-bold">검수 오류: </span>
              <span className="text-white/90">{errorMessage}</span>
            </div>
          </div>
        )}

        {/* Step 3: Results Dashboard */}
        {results && (
          <div id="results-section" className="pt-2">
            <ResultDashboard
              results={results}
              filePreviews={filePreviewMap}
              onReportSpec={(prefill) => setSpecReport({ open: true, prefill })}
              onReset={() => {
                setResults(null);
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
            />
          </div>
        )}
      </main>

      <SuiteFooter
        appName={`ACV (Ad Creative Validator) • ${platformsMetadata.length} Platforms & ${totalPlacementsCount} Placements Supported`}
        emblem={<ACVLogo size={36} showText={false} />}
        onEmblemClick={() => setIsLogoOpen(true)}
        emblemTitle="클릭하여 ACV 로고 아이덴티티 및 고해상도 엠블럼 크게 보기"
        onOpenFeedback={() => setIsFeedbackOpen(true)}
        onOpenDonation={() => setIsDonationOpen(true)}
      />

      {/* Modals */}
      <GuideModal
        isOpen={isGuideOpen}
        onClose={() => setIsGuideOpen(false)}
      />
      <FeedbackModal
        isOpen={isFeedbackOpen}
        onClose={() => setIsFeedbackOpen(false)}
        onOpenSpecReport={() => {
          setIsFeedbackOpen(false);
          setSpecReport({ open: true, prefill: null });
        }}
      />
      <SpecReportModal
        isOpen={specReport.open}
        prefill={specReport.prefill}
        onClose={() => setSpecReport({ open: false, prefill: null })}
      />
      <DonationModal
        isOpen={isDonationOpen}
        onClose={() => setIsDonationOpen(false)}
      />
      <LogoModal
        isOpen={isLogoOpen}
        onClose={() => setIsLogoOpen(false)}
      />
      <NoticeModal />
      <SuiteNavigationDrawer
        isOpen={isSuiteDrawerOpen}
        onClose={() => setIsSuiteDrawerOpen(false)}
        currentApp="acv"
      />
    </div>
  );
};

export default App;
