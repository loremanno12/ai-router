import { useEffect } from "react";
import { createPortal } from "react-dom";
import {
  X,
  Cpu,
  FileText,
  MessageSquare,
  AlignLeft,
  Globe,
  Thermometer,
  Gauge,
  Languages,
} from "lucide-react";
import { cn } from "@/utils.js";
import { Label } from "@/components/Label";
import { Input } from "@/components/Input";
import { Select, SelectItem } from "@/components/Select";
import { Slider } from "@/components/Slider";
import { RadioGroup, RadioGroupItem } from "@/components/RadioGroup";
import { useTranslation } from "@/i18n";

export function PromptSettingsDrawer({
  isOpen,
  onClose,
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
  uiLang,
  setUiLang,
}) {
  const { t } = useTranslation();

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true">
      <button
        type="button"
        aria-label={t("close")}
        className="absolute inset-0 bg-black/60 animate-fade-in transition-opacity duration-ui ease-ui"
        onClick={onClose}
      />

      <aside
        className={cn(
          "relative z-10 flex h-full w-full max-w-[380px] flex-col",
          "bg-surface border-l border-border shadow-glow-subtle",
          "animate-drawer-in"
        )}
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-border px-5">
          <h2 className="text-sm font-semibold text-primary-text">
            {t("settingsTitle")}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className={cn(
              "flex h-8 w-8 items-center justify-center rounded-lg",
              "text-secondary-text hover:bg-surface-hover hover:text-primary-text",
              "transition-all duration-ui ease-ui",
              "focus-visible:outline-none focus-visible:shadow-focus-glow"
            )}
            aria-label={t("close")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          <Field
            icon={Cpu}
            label={t("model")}
          >
            <Input
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              placeholder="qwen2.5:3b"
            />
          </Field>

          <Field icon={FileText} label={t("task")}>
            <Select value={taskType} onChange={(e) => setTaskType(e.target.value)}>
              {Object.entries(t("taskOptions")).map(([key, value]) => (
                <SelectItem key={key} value={key}>
                  {value}
                </SelectItem>
              ))}
            </Select>
          </Field>

          <Field icon={MessageSquare} label={t("tone")}>
            <Select value={tone} onChange={(e) => setTone(e.target.value)}>
              {Object.entries(t("toneOptions")).map(([key, value]) => (
                <SelectItem key={key} value={key}>
                  {value}
                </SelectItem>
              ))}
            </Select>
          </Field>

          <Field icon={AlignLeft} label={t("length")}>
            <Select value={length} onChange={(e) => setLength(e.target.value)}>
              {Object.entries(t("lengthOptions")).map(([key, value]) => (
                <SelectItem key={key} value={key}>
                  {value}
                </SelectItem>
              ))}
            </Select>
          </Field>

          <Field icon={Globe} label={t("targetLang")}>
            <Select
              value={targetLang}
              onChange={(e) => setTargetLang(e.target.value)}
            >
              {Object.entries(t("langOptions")).map(([key, value]) => (
                <SelectItem key={key} value={key}>
                  {value}
                </SelectItem>
              ))}
            </Select>
          </Field>

          <Field
            icon={Thermometer}
            label={`${t("temperature")}: ${temperature.toFixed(2)}`}
          >
            <Slider
              min={0}
              max={1.5}
              step={0.05}
              value={temperature}
              onChange={(e) => setTemperature(parseFloat(e.target.value))}
            />
          </Field>

          <Field icon={Gauge} label={`${t("topP")}: ${topP.toFixed(2)}`}>
            <Slider
              min={0}
              max={1}
              step={0.05}
              value={topP}
              onChange={(e) => setTopP(parseFloat(e.target.value))}
            />
          </Field>

          <Field icon={Languages} label={t("uiLang")}>
            <RadioGroup>
              <RadioGroupItem
                id="lang-it"
                value="it"
                checked={uiLang === "it"}
                onChange={() => setUiLang("it")}
              >
                Italiano
              </RadioGroupItem>
              <RadioGroupItem
                id="lang-en"
                value="en"
                checked={uiLang === "en"}
                onChange={() => setUiLang("en")}
              >
                English
              </RadioGroupItem>
            </RadioGroup>
          </Field>
        </div>
      </aside>
    </div>,
    document.body
  );
}

function Field({ icon: Icon, label, children }) {
  return (
    <div className="space-y-2">
      <Label className="flex items-center gap-2 text-sm text-secondary-text">
        <Icon className="h-4 w-4 text-muted-text" />
        {label}
      </Label>
      {children}
    </div>
  );
}
