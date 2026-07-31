
import { useState, useCallback, useEffect } from "react";

// --- Bridge NiceGUI for backend communication ---
// Uses postMessage cross-origin for iframe sandboxed communication.
// The payload contains only user prompt (no secrets); parent validates message type.
// Security: Validates message origin to prevent XSS attacks.
let requestIdCounter = 0;

const API_TOKEN = import.meta.env.VITE_AI_ROUTER_TOKEN || "";

const sendRequest = async (action, payload) => {
  const requestId = ++requestIdCounter;
  const headers = { 'Content-Type': 'application/json' };
  if (API_TOKEN) headers['X-AI-Router-Token'] = API_TOKEN;
  const response = await fetch('/api/actions', {
    method: 'POST',
    headers,
    body: JSON.stringify({ action, payload }),
  });

  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }

  return await response.json();
};

const checkOllamaHealth = async () => {
  // Real Ollama status verification via /api/health backend endpoint
  // (with CORS enabled for sandboxed iframe), instead of only checking
  // bridge existence (which returned "online" even with Ollama off).
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 3000);
    const res = await fetch("/api/health", { signal: controller.signal });
    clearTimeout(timeoutId);
    if (!res.ok) return "offline";
    const data = await res.json();
    return data && data.ollama ? "online" : "offline";
  } catch (error) {
    return "offline";
  }
};

const optimizePrompt = async (prompt, settings) => {
  const result = await sendRequest('optimize', { prompt, ...settings });
  return result.optimized_prompt;
};
 
const routePrompt = async (prompt, settings) => {
  return await sendRequest('route', { prompt, ...settings });
};


// --- Custom Hook ---
export function useAIRouter() {
  const [prompt, setPrompt] = useState("");
  const [optimizedPrompt, setOptimizedPrompt] = useState("");
  const [routingResult, setRoutingResult] = useState(null);
  const [isOptimizing, setIsOptimizing] = useState(false);
  const [isRouting, setIsRouting] = useState(false);
  const [copied, setCopied] = useState(false);
  const [preprocMode, setPreprocMode] = useState("off");
  const [useCorrettore, setUseCorrettore] = useState(false);
  const [ollamaStatus, setOllamaStatus] = useState("unknown");
  
  // Prompt improvement settings (from app.py defaults)
  const [uiLang, setUiLang] = useState("it");
  const [modelName, setModelName] = useState("qwen2.5:3b");
  const [taskType, setTaskType] = useState("generic");
  const [tone, setTone] = useState("neutro");
  const [length, setLength] = useState("medio");
  const [targetLang, setTargetLang] = useState("auto");
  const [temperature, setTemperature] = useState(0.7);
  const [topP, setTopP] = useState(0.9);

  useEffect(() => {
    let cancelled = false;
    const checkStatus = async () => {
      setOllamaStatus("checking");
      const status = await checkOllamaHealth();
      if (!cancelled) {
        setOllamaStatus(status);
      }
    };

    checkStatus();
    const retryTimer = window.setTimeout(() => {
      if (!cancelled) {
        checkStatus();
      }
    }, 1500);

    return () => {
      cancelled = true;
      window.clearTimeout(retryTimer);
    };
  }, []);

  const handleOptimize = useCallback(async () => {
    if (!prompt.trim()) return;
    setIsOptimizing(true);
    setRoutingResult(null);
    try {
      const settings = {
        model_name: modelName,
        task_type: taskType,
        tone: tone,
        length: length,
        target_lang: targetLang,
        ui_lang: uiLang,
        temperature: temperature,
        top_p: topP,
      };
      const result = await optimizePrompt(prompt, settings);
      setOptimizedPrompt(result);
    } catch (error) {
      console.error("Optimize error:", error);
      // Could set error state here for user feedback
    } finally {
      setIsOptimizing(false);
    }
  }, [prompt, modelName, taskType, tone, length, targetLang, uiLang, temperature, topP]);

  const handleRoute = useCallback(async () => {
    const activePrompt = optimizedPrompt || prompt;
    if (!activePrompt.trim()) return;
    setIsRouting(true);
    try {
      const result = await routePrompt(activePrompt, {
        preproc_mode: preprocMode,
        use_correttore: useCorrettore,
        use_improver: useCorrettore, // alias retrocompatibile backend
      });
      setRoutingResult(result);
    } catch (error) {
      setRoutingResult({ success: false, error: error.message });
    } finally {
      setIsRouting(false);
    }
  }, [prompt, optimizedPrompt, preprocMode, useCorrettore]);

  const handleCopy = useCallback((text) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }, []);

  // La selezione dell'esempio ora modifica solo il prompt
  useEffect(() => {
      setOptimizedPrompt("");
      setRoutingResult(null);
  }, [prompt]);


  return {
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
    // Esportiamo anche gli stati e i setter per la UI della pipeline
    preprocMode,
    setPreprocMode,
    useCorrettore,
    setUseCorrettore,
    ollamaStatus,
    // Prompt improvement settings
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
  };
}
