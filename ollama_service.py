"""Servizio Ollama per miglioramento prompt e validazione."""
import logging
import re
import time
from typing import Any, Dict, Optional

import requests

# Assumiamo che Config sia importato correttamente dal tuo progetto
from config import Config

logger = logging.getLogger(__name__)

# Pattern per rimuovere prefissi chiacchieroni che i modelli LLM spesso aggiungono
PREFIX_PATTERNS = (
    r"^\s*ecco il prompt migliorato:\s*",
    r"^\s*prompt migliorato:\s*",
    r"^\s*ecco:\s*",
    r"^\s*here is the improved prompt:\s*",
    r"^\s*improved prompt:\s*",
    r"^\s*sicuramente! ecco una versione migliorata:\s*",
)

def validate_prompt(prompt: str) -> tuple[bool, str]:
    # Valida l'input dell'utente prima dell'invio.
    if not prompt:
        return False, "Il prompt non può essere vuoto"
    if not isinstance(prompt, str):
        return False, "Il prompt deve essere una stringa"
    
    prompt = prompt.strip()
    if not prompt:
        return False, "Il prompt non può contenere solo spazi"
    if len(prompt) > 5000:
        return False, "Il prompt è troppo lungo (max 5000 caratteri)"
    
    return True, ""

def _detect_prompt_profile(prompt: str) -> str:
    # Rileva il tipo di prompt per personalizzare le istruzioni di sistema.
    prompt_lower = prompt.lower()
    if any(token in prompt_lower for token in ("python", "javascript", "sql", "bug", "debug", "api", "codice", "script")):
        return "technical"
    if any(token in prompt_lower for token in ("spiega", "explain", "riassumi", "summary", "analizza", "analyze")):
        return "explanatory"
    if any(token in prompt_lower for token in ("story", "creative", "campagna", "marketing", "copy", "brand", "post social")):
        return "creative"
    return "general"

def _build_system_instruction(prompt: str, target_model: Optional[str]) -> str:
    # Costruisce il system prompt per il 'Prompt Engineer'.
    profile = _detect_prompt_profile(prompt)
    profile_rules = {
        "technical": "Privilegia vincoli chiari, input/output attesi, linguaggio o stack e criteri di qualità verificabili.",
        "explanatory": "Privilegia pubblico target, livello di profondità, struttura della risposta ed esempi concreti.",
        "creative": "Privilegia tono, audience, formato, obiettivo e stile desiderato.",
        "general": "Privilegia chiarezza, contesto, output atteso e criteri di completezza.",
    }
    
    target_hint = (
        f"Il router suggerisce come modello di destinazione '{target_model}'. "
        "Ottimizza il prompt per questo tipo di architettura senza citarla nel testo finale."
        if target_model else "Rendi il prompt robusto e universale."
    )

    return (
        "Sei un prompt engineer senior. Devi migliorare il prompt dell'utente mantenendo invariato l'obiettivo.\n"
        "Rispondi nella stessa lingua del prompt originale.\n"
        "Restituisci SOLO il prompt finale. NO spiegazioni, NO introduzioni, NO virgolette, NO markdown.\n"
        "Se il prompt è già ottimo, rifinisci solo i dettagli.\n"
        f"Regola specifica: {profile_rules[profile]}\n"
        f"{target_hint}"
    )

def _get_task_label(task_key: str, ui_lang: str = "it") -> str:
    # Restituisce l'etichetta per il tipo di task.
    labels_it = {
        "generic": "assistente generico",
        "coding": "coding e debug",
        "creative": "scrittura creativa",
        "technical": "scrittura tecnica / documentazione",
        "rewrite": "riscrittura / traduzione",
    }
    labels_en = {
        "generic": "general assistant",
        "coding": "coding and debugging",
        "creative": "creative writing",
        "technical": "technical writing / documentation",
        "rewrite": "rewriting / paraphrasing / translation",
    }
    return labels_en.get(task_key, task_key) if ui_lang == "en" else labels_it.get(task_key, task_key)

def _length_description(length: str, ui_lang: str) -> str:
    # Traduce la lunghezza in una descrizione per il modello.
    if ui_lang == "en":
        return {
            "breve": "very short (1-2 sentences, max 50 words)",
            "medio": "medium (3-5 sentences, 50-150 words)",
            "dettagliato": "detailed (one or more paragraphs, 150+ words)"
        }.get(length, length)
    else:
        return {
            "breve": "molto breve (1-2 frasi, max 50 parole)",
            "medio": "medio (3-5 frasi, 50-150 parole)",
            "dettagliato": "dettagliato (uno o più paragrafi, 150+ parole)"
        }.get(length, length)

def _build_system_instruction_with_params(
    task_type: str, tone: str, length: str, target_lang: str, ui_lang: str = "it"
) -> str:
    # Costruisce il system prompt basato sui parametri specifici (logica da engine.py).
    # Gestione di "auto" per target_lang
    if target_lang == "auto":
        target_lang = "English" if ui_lang == "en" else "italiano"
    
    length_desc = _length_description(length, ui_lang)
    
    if ui_lang == "en":
        return (
            "You are an expert Prompt Engineer and writing assistant.\n\n"
            "Your job:\n"
            "1. Take the user's raw prompt.\n"
            "2. Clarify, structure, and expand it so it becomes unambiguous and explicit about goals, constraints, and style.\n"
            f"3. Adapt it for: {_get_task_label(task_type, 'en')}.\n"
            f"4. Respect Tone: {tone}; Length: {length_desc}; Output language: {target_lang}.\n\n"
            "Return ONLY the improved prompt, without explanations, notes, or extra text."
        )
    return (
        "Sei un Prompt Engineer esperto e assistente di scrittura.\n\n"
        "Il tuo compito:\n"
        "1. Prendere il prompt grezzo dell'utente.\n"
        "2. Riscriverlo in modo chiaro, strutturato (obiettivo, contesto, vincoli, formato output) e non ambiguo.\n"
        f"3. Adattarlo a: {_get_task_label(task_type, 'it')}.\n"
        f"4. Rispettare Tono: {tone}; Lunghezza: {length_desc}; Lingua output: {target_lang}.\n\n"
        "Restituisci SOLO il prompt migliorato, senza spiegazioni, note o testo aggiuntivo."
    )

def _cleanup_improved_prompt(text: str) -> str:
    # Pulisce l'output del modello rimuovendo fuffa e blocchi di codice.
    cleaned = (text or "").strip()
    
    # Rimuove prefissi comuni
    for pattern in PREFIX_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    
    # Rimuove virgolette esterne residue
    cleaned = cleaned.strip().strip('"').strip("'").strip()
    
    # Rimuove i blocchi di codice markdown se il modello ha racchiuso tutto lì dentro
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        
    return cleaned.strip()

def _request_prompt_optimization_with_params(
    prompt: str, 
    system_instruction: str, 
    config: Config,
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
    top_p: Optional[float] = None,
) -> requests.Response:
    # Gestisce la chiamata fisica a Ollama con parametri personalizzati.
    model = model_name or config.OLLAMA_MODEL
    temp = temperature if temperature is not None else config.OLLAMA_TEMPERATURE
    top_p_val = top_p if top_p is not None else config.OLLAMA_TOP_P
    
    options = {
        "temperature": temp,
        "top_p": top_p_val,
        "num_predict": config.OLLAMA_NUM_PREDICT,
    }
    safe_options = {k: v for k, v in options.items() if v is not None}
    headers = {"Content-Type": "application/json"}

    chat_url = f"{config.OLLAMA_BASE_URL}/api/chat"
    user_content = f"Improve this prompt following every best practice:\n\n{prompt.strip()}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_content},
        ],
        "stream": False,
        "options": safe_options,
    }

    response = requests.post(chat_url, json=payload, headers=headers, timeout=config.OLLAMA_TIMEOUT)
    
    if response.status_code == 404:
        try:
            err_msg = response.json().get("error", "").lower()
            if "not found" in err_msg or "model" in err_msg:
                return response # È il modello, inutile cambiare endpoint
        except Exception:
            pass

        logger.warning("Fallback a /api/generate per Ollama")
        generate_url = f"{config.OLLAMA_BASE_URL}/api/generate"
        generate_payload = {
            "model": model,
            "prompt": user_content,
            "system": system_instruction,
            "stream": False,
            "options": safe_options,
        }
        return requests.post(generate_url, json=generate_payload, headers=headers, timeout=config.OLLAMA_TIMEOUT)
    
    return response

def check_ollama_health(config: Config) -> bool:
    """Verifica se Ollama è attivo.

    Supporta sia il flusso normale con /api/tags e modello installato,
    sia un endpoint mock/compatibile che espone /api/health con payload
    come {"ollama": true}.
    """
    base_url = config.OLLAMA_BASE_URL.rstrip("/")
    endpoints = [
        f"{base_url}/api/tags",
        f"{base_url}/api/health",
        "http://127.0.0.1:8000/api/health",
        "http://localhost:8000/api/health",
    ]

    for endpoint in endpoints:
        try:
            response = requests.get(endpoint, timeout=5)
        except Exception:
            continue

        if endpoint.endswith("/api/tags"):
            if response.status_code != 200:
                continue
            try:
                models = response.json().get("models", [])
            except Exception:
                continue
            names = [m.get("name", "") for m in models if isinstance(m, dict)]
            if config.OLLAMA_MODEL in names or any(config.OLLAMA_MODEL in n for n in names):
                logger.info("Modello %s trovato", config.OLLAMA_MODEL)
                return True
            continue

        if response.status_code != 200:
            continue

        try:
            payload = response.json()
        except Exception:
            continue

        if isinstance(payload, dict):
            if payload.get("ollama") is True:
                logger.info("Health endpoint online: %s", endpoint)
                return True
            if isinstance(payload.get("status"), str) and payload.get("status").lower() in {"ok", "online", "running", "ready"}:
                logger.info("Health endpoint online: %s", endpoint)
                return True

    logger.warning("Ollama non disponibile o modello non installato localmente")
    return False



def improve_prompt_with_ollama(
    prompt: str, 
    config: Config, 
    target_model: Optional[str] = None,
    model_name: Optional[str] = None,
    task_type: str = "generic",
    tone: str = "neutro",
    length: str = "medio",
    target_lang: str = "auto",
    ui_lang: str = "it",
    temperature: Optional[float] = None,
    top_p: Optional[float] = None,
) -> Dict[str, Any]:
     # Punto di ingresso principale per il miglioramento del prompt.
    try:
        # 1. Validazione
        is_valid, error_msg = validate_prompt(prompt)
        if not is_valid:
            return {"success": False, "error": error_msg, "improved_prompt": None, "original_prompt": prompt, "elapsed_time": 0}

        # 2. Preparazione - usa i nuovi parametri se forniti, altrimenti fallback alla logica esistente
        if task_type or tone or length or target_lang:
            system_instruction = _build_system_instruction_with_params(
                task_type, tone, length, target_lang, ui_lang
            )
        else:
            system_instruction = _build_system_instruction(prompt, target_model)
        
        start_time = time.time()
        
        # 3. Esecuzione richiesta con parametri personalizzati
        response = _request_prompt_optimization_with_params(
            prompt, system_instruction, config, model_name, temperature, top_p
        )
        elapsed_time = time.time() - start_time

        # 4. Gestione Errori HTTP espliciti da Ollama
        if not response.ok:
            error_detail = "Errore API"
            try:
                error_detail = response.json().get("error", response.text)
            except Exception:
                error_detail = response.text
            return {"success": False, "error": f"Ollama Error: {error_detail}", "improved_prompt": None, "original_prompt": prompt, "elapsed_time": elapsed_time}

        # 5. Parsing Risposta (gestisce sia chat che generate)
        result = response.json()
        message = result.get("message")
        raw_text = message.get("content", "") if message else result.get("response", "")
        
        improved_prompt = _cleanup_improved_prompt(raw_text)

        if not improved_prompt:
            return {"success": False, "error": "Il modello ha restituito una risposta vuota", "improved_prompt": None, "original_prompt": prompt, "elapsed_time": elapsed_time}

        return {
            "success": True,
            "error": None,
            "improved_prompt": improved_prompt,
            "original_prompt": prompt,
            "target_model": target_model,
            "elapsed_time": elapsed_time,
        }

    except requests.exceptions.Timeout:
        return {"success": False, "error": "Timeout Ollama", "improved_prompt": None, "original_prompt": prompt, "elapsed_time": config.OLLAMA_TIMEOUT}
    except requests.exceptions.ConnectionError:
        return {"success": False, "error": "Connessione Ollama fallita", "improved_prompt": None, "original_prompt": prompt, "elapsed_time": 0}
    except Exception as e:
        logger.exception("Errore imprevisto nel servizio Ollama")
        return {"success": False, "error": str(e), "improved_prompt": None, "original_prompt": prompt, "elapsed_time": 0}
