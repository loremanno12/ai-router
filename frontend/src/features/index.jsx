import { useState } from "react";
import {
  Header,
  PromptInput,
  OptimizedPrompt,
  RoutingResult,
  RoutingSkeleton,
  ExamplesPanel,
  PipelineControls,
  ActionBar,
} from "./components";
import { useAIRouter } from "./useAIRouter";
import { I18nProvider } from "@/i18n";

export default function AIRouter() {
  const router = useAIRouter();
  const {
    prompt,
    setPrompt,
    optimizedPrompt,
    routingResult,
    isOptimizing,
    isRouting,
    copied,
    handleOptimize,
    handleRoute,
    handleCopy,
    preprocMode,
    setPreprocMode,
    useCorrettore,
    setUseCorrettore,
    ollamaStatus,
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
  } = router;

  const [showExamples, setShowExamples] = useState(false);

  const handleExampleSelect = (examplePrompt) => {
    setPrompt(examplePrompt);
  };

  return (
    <I18nProvider lang={uiLang} setLang={setUiLang}>
      <div className="flex min-h-screen flex-col bg-app font-sans">
        <Header ollamaStatus={ollamaStatus} />

        <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 px-6 py-6">
          <PipelineControls
            preprocMode={preprocMode}
            setPreprocMode={setPreprocMode}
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

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <PromptInput
              prompt={prompt}
              setPrompt={setPrompt}
              isOptimizing={isOptimizing}
              isRouting={isRouting}
            />
            <OptimizedPrompt
              optimizedPrompt={optimizedPrompt}
              onCopy={handleCopy}
              copied={copied}
            />
          </div>

          <ActionBar
            prompt={prompt}
            optimizedPrompt={optimizedPrompt}
            onOptimize={handleOptimize}
            onRoute={handleRoute}
            isOptimizing={isOptimizing}
            isRouting={isRouting}
            ollamaStatus={ollamaStatus}
          />

          {isRouting ? (
            <RoutingSkeleton />
          ) : (
            <RoutingResult routingResult={routingResult} />
          )}

          <ExamplesPanel
            onSelect={handleExampleSelect}
            showExamples={showExamples}
            setShowExamples={setShowExamples}
          />
        </main>
      </div>
    </I18nProvider>
  );
}
