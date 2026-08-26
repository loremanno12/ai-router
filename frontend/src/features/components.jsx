import { useState, useEffect, useRef } from "react";
import React from "react";
import {
  ChevronDown,
  Code,
  FileText,
  Lightbulb,
  TrendingUp,
  PenTool,
  Copy,
  Check,
  Sparkles,
  Zap,
  CircleAlert as AlertCircle,
  Settings,
} from "lucide-react";
import { cn } from "@/utils.js";
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Textarea } from "@/components/Textarea";
import { PromptSettingsDrawer } from "./PromptSettings";
import { useTranslation } from "@/i18n";

/* ─── Status Badge (unico) ─── */
export function StatusBadge({ ollamaStatus }) {
  const { t } = useTranslation();
  const isOnline = ollamaStatus === "online";

  return (
    <div
      className={cn(
        "inline-flex h-9 items-center gap-2 px-3 rounded-pill",
        "border border-border bg-surface text-badge font-mono",
        "transition-all duration-ui ease-ui"
      )}
    >
      <span
        className={cn(
          "h-2 w-2 rounded-full shrink-0",
          isOnline ? "bg-status-online animate-pulse" : "bg-status-offline"
        )}
      />
      <span className="text-secondary-text">
        {isOnline ? t("statusReady") : t("statusOffline")}
      </span>
    </div>
  );
}

/* ─── Header 56px ─── */
export function Header({ ollamaStatus }) {
  const { t } = useTranslation();

  return (
    <header className="h-14 shrink-0 border-b border-border px-6">
      <div className="mx-auto flex h-full max-w-5xl items-center justify-between">
        <h1 className="h1-gradient text-[1.75rem] leading-none">
          {t("appName")}
        </h1>
        <StatusBadge ollamaStatus={ollamaStatus} />
      </div>
    </header>
  );
}

/* Segmented Control Mode */
const ModeSegmented = React.memo(function ModeSegmented({ value, onChange }) {
  const { t, lang } = useTranslation();
  const [sliderStyle, setSliderStyle] = useState({ left: 0, width: 0 });
  const tabsRef = useRef({});
  const timeoutRef = useRef(null);

  const modes = [
    { id: "off", label: t("modeOff"), Icon: Zap },
    { id: "light", label: t("modeLight"), Icon: Lightbulb },
    { id: "full", label: t("modeFull"), Icon: Sparkles },
  ];

  useEffect(() => {
    const updateSlider = () => {
      const activeTab = tabsRef.current[value];
      if (activeTab) {
        setSliderStyle({
          left: activeTab.offsetLeft,
          width: activeTab.offsetWidth,
        });
      }
    };
    
    const debouncedUpdate = () => {
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
      }
      timeoutRef.current = setTimeout(updateSlider, 100);
    };
    
    updateSlider();
    window.addEventListener("resize", debouncedUpdate);
    return () => {
      window.removeEventListener("resize", debouncedUpdate);
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
      }
    };
  }, [value, lang]);

  return (
    <div
      className={cn(
        "relative inline-flex h-9 items-center overflow-hidden rounded-pill",
        "border border-border bg-surface p-0.5"
      )}
      role="tablist"
      aria-label={t("mode")}
    >
      <div
        className={cn(
          "absolute top-0.5 bottom-0.5 z-0 rounded-pill",
          "bg-primary shadow-glow-subtle",
          "transition-all duration-ui ease-ui"
        )}
        style={{
          left: `${sliderStyle.left}px`,
          width: `${sliderStyle.width}px`,
        }}
      />
      {modes.map(({ id, label, Icon }) => {
        const isActive = value === id;
        return (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={isActive}
            ref={(el) => {
              tabsRef.current[id] = el;
            }}
            onClick={() => onChange(id)}
            className={cn(
              "relative z-10 flex h-8 items-center gap-1.5 rounded-pill px-3.5",
              "text-xs font-medium select-none",
              "transition-colors duration-ui ease-ui",
              "focus-visible:outline-none",
              isActive
                ? "text-white"
                : "text-secondary-text hover:text-primary-text"
            )}
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{label}</span>
          </button>
        );
      })}
    </div>
  );
});

/* ─── Control Bar ─── */
export function PipelineControls({
  preprocMode,
  setPreprocMode,
  uiLang,
  setUiLang,
  modelName,
  setModelName,
  taskType,
  setTaskType,
  tone,
  setTone,
  length,
  setLength,
  targetLang,
  setTargetLang,
  temperature,
  setTemperature,
  topP,
  setTopP,
}) {
  const { t } = useTranslation();
  const [showSettings, setShowSettings] = useState(false);

  return (
    <>
      <div className="flex w-full flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <ModeSegmented value={preprocMode} onChange={setPreprocMode} />
        </div>

        <button
          type="button"
          onClick={() => setShowSettings(true)}
          className={cn(
            "inline-flex h-9 items-center justify-center gap-2 rounded-pill px-3",
            "border border-border bg-surface text-xs font-medium",
            "text-secondary-text hover:text-primary-text hover:bg-surface-hover",
            "transition-all duration-ui ease-ui",
            "focus-visible:outline-none focus-visible:shadow-focus-glow"
          )}
        >
          <Settings className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{t("settings")}</span>
        </button>
      </div>

      <PromptSettingsDrawer
        isOpen={showSettings}
        onClose={() => setShowSettings(false)}
        uiLang={uiLang}
        setUiLang={setUiLang}
        modelName={modelName}
        setModelName={setModelName}
        taskType={taskType}
        setTaskType={setTaskType}
        tone={tone}
        setTone={setTone}
        length={length}
        setLength={setLength}
        targetLang={targetLang}
        setTargetLang={setTargetLang}
        temperature={temperature}
        setTemperature={setTemperature}
        topP={topP}
        setTopP={setTopP}
      />
    </>
  );
}

/* ─── Prompt panels (griglia 2 colonne uguali) ─── */
export function PromptInput({
  prompt,
  setPrompt,
  isOptimizing,
  isRouting,
}) {
  const { t } = useTranslation();

  return (
    <div className="flex h-full flex-col gap-3">
      <label className="text-sm font-medium text-primary-text">
        {t("yourPrompt")}
      </label>
      <Textarea
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder={t("promptPlaceholder")}
        disabled={isOptimizing || isRouting}
        className="flex-1"
      />
    </div>
  );
}

export function OptimizedPrompt({ optimizedPrompt, onCopy, copied }) {
  const { t } = useTranslation();

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex h-5 items-center justify-between">
        <label className="text-sm font-medium text-primary-text">
          {t("optimizedPrompt")}
        </label>
        {optimizedPrompt ? (
          <button
            type="button"
            onClick={() => onCopy(optimizedPrompt)}
            className={cn(
              "inline-flex items-center gap-1.5 text-xs text-secondary-text",
              "hover:text-primary transition-colors duration-ui ease-ui",
              "focus-visible:outline-none focus-visible:shadow-focus-glow rounded-lg px-1"
            )}
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-status-online" />
                <span className="text-status-online">{t("copied")}</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>{t("useInPrompt")}</span>
              </>
            )}
          </button>
        ) : null}
      </div>

      {optimizedPrompt ? (
        <div
          className={cn(
            "min-h-prompt flex-1 overflow-y-auto rounded-lg border border-border bg-surface p-4",
            "text-sm text-primary-text whitespace-pre-wrap leading-relaxed"
          )}
        >
          {optimizedPrompt}
        </div>
      ) : (
        <div
          className={cn(
            "min-h-prompt flex-1 rounded-lg border border-border bg-surface p-4",
            "text-sm text-muted-text font-normal not-italic"
          )}
        >
          {t("optimizedEmpty")}
        </div>
      )}
    </div>
  );
}

/* ─── Action Bar ─── */
export function ActionBar({
  prompt,
  optimizedPrompt,
  onOptimize,
  onRoute,
  isOptimizing,
  isRouting,
  ollamaStatus,
}) {
  const { t } = useTranslation();
  const isOffline = ollamaStatus !== "online";
  // Optimize requires Ollama; Route uses backend only — never blocked by Ollama
  const canOptimize =
    Boolean(prompt.trim()) && !isOptimizing && !isRouting && !isOffline;
  const canRoute =
    Boolean((optimizedPrompt || prompt).trim()) && !isRouting && !isOptimizing;

  return (
    <div className="flex w-full flex-col gap-3 sm:flex-row">
      <div className="relative flex group sm:flex-1">
        <Button
          variant="secondary"
          onClick={onOptimize}
          disabled={!canOptimize}
          isLoading={isOptimizing}
          className="w-full h-[44px]"
          title={isOffline ? t("optimizeRequiresOllama") : undefined}
        >
          {!isOptimizing && <Sparkles className="h-4 w-4 shrink-0" style={{ lineHeight: 1 }} />}
          <span>{isOptimizing ? t("optimizing") : t("optimizePrompt")}</span>
        </Button>
        {isOffline && (
          <div
            className={cn(
              "pointer-events-none absolute -top-10 left-1/2 z-20 -translate-x-1/2",
              "whitespace-nowrap rounded-lg border border-border bg-surface px-3 py-1.5",
              "text-xs text-secondary-text opacity-0 shadow-glow-subtle",
              "transition-opacity duration-ui ease-ui",
              "group-hover:opacity-100"
            )}
            role="tooltip"
          >
            {t("optimizeRequiresOllama")}
          </div>
        )}
      </div>

      <Button
        variant="default"
        onClick={onRoute}
        disabled={!canRoute}
        isLoading={isRouting}
        className="w-full sm:flex-1 h-[44px]"
      >
        {!isRouting && <Zap className="h-4 w-4 shrink-0" style={{ lineHeight: 1 }} />}
        <span>{isRouting ? t("routing") : t("sendToAi")}</span>
      </Button>
    </div>
  );
}

/* ─── Examples Accordion ─── */
const EXAMPLE_KEYS = [
  { icon: Code, key: "code" },
  { icon: Lightbulb, key: "concepts" },
  { icon: FileText, key: "debugging" },
  { icon: TrendingUp, key: "optimization" },
  { icon: PenTool, key: "creative" },
];

function ExampleButton({ icon: Icon, category, prompt, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "w-full p-3 rounded-lg border border-border bg-surface text-left",
        "flex items-start gap-3 group",
        "hover:bg-surface-hover hover:border-primary/30",
        "transition-all duration-ui ease-ui",
        "focus-visible:outline-none focus-visible:shadow-focus-glow"
      )}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted-text transition-colors duration-ui group-hover:text-primary" />
      <div className="min-w-0 flex-1">
        <p className="mb-1 text-xs text-muted-text">{category}</p>
        <p className="line-clamp-2 text-sm text-primary-text">{prompt}</p>
      </div>
    </button>
  );
}

export const ExamplesPanel = React.memo(function ExamplesPanel({ onSelect, showExamples, setShowExamples }) {
  const { t } = useTranslation();
  const contentRef = useRef(null);
  const [height, setHeight] = useState(0);

  useEffect(() => {
    if (!showExamples) {
      setHeight(0);
      return;
    }

    if (contentRef.current) {
      setHeight(contentRef.current.scrollHeight);
      
      // Use ResizeObserver for better performance
      const resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) {
          setHeight(entry.contentRect.height);
        }
      });
      
      resizeObserver.observe(contentRef.current);
      
      return () => {
        resizeObserver.disconnect();
      };
    }
  }, [showExamples]);

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface">
      <button
        type="button"
        onClick={() => setShowExamples(!showExamples)}
        className={cn(
          "flex w-full items-center justify-between px-4 py-3",
          "hover:bg-surface-hover transition-colors duration-ui ease-ui",
          "focus-visible:outline-none focus-visible:shadow-focus-glow"
        )}
      >
        <span className="text-sm font-medium text-primary-text">
          {t("examples")}
        </span>
        <ChevronDown
          className={cn(
            "h-4 w-4 text-secondary-text transition-transform duration-ui ease-ui",
            showExamples && "rotate-180"
          )}
        />
      </button>

      <div
        className="overflow-hidden transition-all duration-ui ease-ui"
        style={{ height }}
      >
        <div
          ref={contentRef}
          className="grid grid-cols-1 gap-2 border-t border-border p-4 md:grid-cols-2"
        >
          {EXAMPLE_KEYS.map(({ icon, key }) => (
            <ExampleButton
              key={key}
              icon={icon}
              category={t(`examplesCategories.${key}`)}
              prompt={t(`examplesPrompts.${key}`)}
              onClick={() => onSelect(t(`examplesPrompts.${key}`))}
            />
          ))}
        </div>
      </div>
    </div>
  );
});

/* ─── Routing Result ─── */
function ProgressBar({ value, isSelected }) {
  return (
    <div className="h-1.5 w-24 overflow-hidden rounded-pill bg-border">
      <div
        className={cn(
          "h-full rounded-pill transition-all duration-ui ease-ui",
          isSelected ? "bg-primary" : "bg-muted-text/40"
        )}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

function ModelRanking({ models, selectedModel }) {
  return (
    <div className="space-y-2">
      {models.map(([model, probability], index) => {
        const percentage = Math.round(probability * 100);
        const isSelected = model === selectedModel;
        return (
          <div key={model} className="flex items-center gap-3">
            <span className="w-6 text-sm text-muted-text">{index + 1}.</span>
            <span
              className={cn(
                "flex-1 text-sm",
                isSelected
                  ? "font-medium text-primary-text"
                  : "text-secondary-text"
              )}
            >
              {model}
            </span>
            <ProgressBar value={percentage} isSelected={isSelected} />
            <span className="w-10 text-xs text-muted-text">{percentage}%</span>
          </div>
        );
      })}
    </div>
  );
}

export const RoutingResult = React.memo(function RoutingResult({ routingResult }) {
  const { t } = useTranslation();

  if (!routingResult) {
    return (
      <Card>
        <p className="text-sm text-muted-text">{t("noResult")}</p>
      </Card>
    );
  }

  if (!routingResult.success) {
    return (
      <Card>
        <div className="mb-2 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 text-status-offline" />
          <span className="text-sm font-medium text-status-offline">
            {t("routingFailed")}
          </span>
        </div>
        <p className="text-sm text-secondary-text">{routingResult.error}</p>
      </Card>
    );
  }

  // Use the first model's probability as confidence if available, otherwise use explicit confidence field
  let confidence = routingResult.confidence;
  
  // If no explicit confidence, try to derive it from ranking or all_probabilities
  if (confidence === undefined || confidence === null) {
    if (routingResult.ranking && routingResult.ranking.length > 0) {
      // Use the score of the first (recommended) model from ranking
      confidence = routingResult.ranking[0].score;
    } else if (routingResult.all_probabilities && routingResult.recommended_model) {
      // Use the probability of the recommended model
      confidence = routingResult.all_probabilities[routingResult.recommended_model] || 0;
    } else {
      confidence = 0;
    }
  }
  
  const confidencePercent = Math.round(confidence * 100);
  const isLowConfidence = confidence < 0.5;
  const rankingItems = routingResult.ranking
    ? routingResult.ranking.map((item) => [item.model, item.score])
    : routingResult.all_probabilities
      ? Object.entries(routingResult.all_probabilities)
          .sort((a, b) => b[1] - a[1])
          .slice(0, 3)
      : [];

  return (
    <div className="space-y-3">
      <label className="text-sm font-medium text-secondary-text">
        {t("routingResult")}
      </label>
      <Card>
        <div className="space-y-4">
          <div>
            <label className="text-xs font-medium uppercase tracking-widest text-muted-text">
              {t("selectedModel")}
            </label>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <div className="rounded-lg border border-primary bg-primary/15 px-4 py-2 font-medium text-primary">
                {routingResult.recommended_model}
              </div>
              <div className="text-sm text-secondary-text">
                {confidencePercent}% {t("confidence")}
              </div>
            </div>
          </div>

          {routingResult.reasons?.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {routingResult.reasons.map((reason, i) => (
                <span
                  key={i}
                  className="rounded-pill border border-primary/20 bg-primary/10 px-2.5 py-0.5 text-xs text-primary"
                >
                  {reason}
                </span>
              ))}
            </div>
          )}

          {isLowConfidence && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-400/30 bg-amber-400/10 p-3">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <p className="text-sm text-secondary-text">{t("lowConfidence")}</p>
            </div>
          )}

          {rankingItems.length > 0 && (
            <div>
              <label className="text-xs font-medium uppercase tracking-widest text-muted-text">
                {t("topCandidates")}
              </label>
              <div className="mt-3">
                <ModelRanking
                  models={rankingItems}
                  selectedModel={routingResult.recommended_model}
                />
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
});

export function RoutingSkeleton() {
  return (
    <div className="space-y-3 animate-pulse">
      <div className="h-4 w-1/4 rounded-lg bg-surface-hover" />
      <div className="rounded-lg border border-border bg-surface p-5">
        <div className="mb-3 flex items-center justify-between">
          <div className="h-6 w-1/3 rounded-lg bg-surface-hover" />
          <div className="h-4 w-20 rounded-lg bg-surface-hover" />
        </div>
        <div className="space-y-2">
          <div className="h-1.5 w-full rounded-pill bg-surface-hover" />
          <div className="flex justify-between">
            <div className="h-3 w-16 rounded-lg bg-surface-hover" />
            <div className="h-3 w-12 rounded-lg bg-surface-hover" />
          </div>
        </div>
        <div className="mt-4 space-y-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="flex items-center gap-2">
              <div className="h-4 w-8 rounded-lg bg-surface-hover" />
              <div className="h-3 flex-1 rounded-lg bg-surface-hover" />
              <div className="h-4 w-16 rounded-lg bg-surface-hover" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
