"""
NiceGUI orchestrator che serve la UI buildata in `frontend` e fa da bridge
tra l'iframe (frontend) e i moduli Python (`predictor`, `ollama_service`).

Design (corretto):
- monta i file statici in `/frontend` (serve `index.html` generato da Vite)
- la pagina principale `/` è una **pagina NiceGUI** con un iframe full-screen
  e un timer che esegue il polling delle richieste dall'iframe
- l'iframe comunica con il genitore via `postMessage` (no allow-same-origin)
- il backend risponde chiamando `window.__ai_router_dispatch__` passando
  la risposta come argomento a `ui.run_javascript` (anti‑injection)
- endpoint `/api/health` per verifica stato Ollama/modello (con CORS)
"""
import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import json
import logging
import os
import hmac
from typing import Any

from nicegui import ui, app
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from config import Config

# Lazy‑loaded heavy components (inizializzati in `run()`)
ModelCache = None
predict_model = None
predict_with_pipeline = None
improve_prompt_with_ollama = None
check_ollama_health = None
MetricsCollector = None

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def _handle_backend_request(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Elabora una richiesta del frontend e restituisce il payload di risposta."""
    response_payload: dict[str, Any] = {'success': False, 'error': 'unknown'}

    try:
        if action == 'optimize':
            prompt = payload.get('prompt', '')
            model_name = payload.get('model_name')
            task_type = payload.get('task_type', 'generic')
            tone = payload.get('tone', 'neutro')
            length = payload.get('length', 'medio')
            target_lang = payload.get('target_lang', 'auto')
            ui_lang = payload.get('ui_lang', 'it')
            temperature = payload.get('temperature')
            top_p = payload.get('top_p')

            result = improve_prompt_with_ollama(
                prompt, config, target_model=None,
                model_name=model_name, task_type=task_type, tone=tone,
                length=length, target_lang=target_lang, ui_lang=ui_lang,
                temperature=temperature, top_p=top_p
            )
            response_payload = {
                'optimized_prompt': result.get('improved_prompt'),
                'success': result.get('success', False),
                'error': result.get('error'),
                'elapsed_time': result.get('elapsed_time'),
            }

        elif action == 'route':
            prompt = payload.get('prompt', '')
            preproc_mode = payload.get('preproc_mode', 'off')
            use_improver = payload.get('use_improver', False)

            if preproc_mode != 'off' or use_improver:
                result = predict_with_pipeline(
                    prompt, config, model_cache,
                    preproc_mode=preproc_mode, use_improver=use_improver
                )
                final_routing = result.get('final_routing') or result.get('initial_routing')
                response_payload = {
                    'recommended_model': final_routing.get('recommended_model') if final_routing else None,
                    'confidence': final_routing.get('confidence') if final_routing else None,
                    'all_probabilities': final_routing.get('all_probabilities') if final_routing else None,
                    'reasons': final_routing.get('reasons') if final_routing else None,
                    'ranking': final_routing.get('ranking') if final_routing else None,
                    'routing_changed': result.get('routing_changed', False),
                    'preprocessed_prompt': result.get('preprocessed_prompt'),
                    'improved_prompt': result.get('improved_prompt'),
                    'success': result.get('success', False),
                    'error': result.get('error'),
                    'timing': result.get('timing'),
                }
            else:
                result = predict_model(prompt, config, model_cache)
                response_payload = {
                    'recommended_model': result.get('recommended_model') or result.get('predicted_model'),
                    'confidence': result.get('confidence'),
                    'all_probabilities': result.get('all_probabilities'),
                    'reasons': result.get('reasons'),
                    'ranking': result.get('ranking'),
                    'success': result.get('success', False),
                    'error': result.get('error'),
                }
        else:
            response_payload = {'success': False, 'error': f'unknown action {action}'}
    except Exception as e:
        logger.exception('Errore elaborando richiesta %s', action)
        response_payload = {'success': False, 'error': str(e)}

    return response_payload


def _consteq(a: str, b: str) -> bool:
    """Confronto a tempo costante per evitare timing attack sul token."""
    return hmac.compare_digest(a, b)


def _static_dir_path() -> str:
    root = os.path.dirname(__file__)
    candidate = os.path.join(root, 'frontend')
    if os.path.isdir(os.path.join(candidate, 'dist')):
        return os.path.join(candidate, 'dist')
    return candidate


config = None
model_cache = None
metrics_collector = None

static_root = _static_dir_path()


# =============================================================================
#  Montaggio file statici e endpoint accessori (senza toccare la root)
# =============================================================================
def _setup_static_and_health() -> None:
     # Monta i file statici e registra l'endpoint /api/health (non la root).
    
    # --- Definizione classe custom per bypassare il blocco CORS di Vite ---
    try:
        from starlette.staticfiles import StaticFiles
        
        class CORSStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                response = await super().get_response(path, scope)
                # Forza l'header CORS su ogni file per l'iframe origin="null"
                response.headers['Access-Control-Allow-Origin'] = '*'
                return response
    except Exception:
        logger.exception("Impossibile importare StaticFiles")
        return

    # --- Static files ---
    if os.path.isdir(static_root):
        try:
            # Usiamo CORSStaticFiles invece di StaticFiles
            app.mount('/frontend', CORSStaticFiles(directory=static_root), name='frontend')
            logger.info('Static files mounted at /frontend -> %s', static_root)

            # Mount aggiuntivi per /assets e /manifest.json (se presenti)
            assets_dir = os.path.join(static_root, 'assets')
            if os.path.isdir(assets_dir):
                app.mount('/assets', CORSStaticFiles(directory=assets_dir), name='assets')
                logger.info('Mounted assets at /assets -> %s', assets_dir)
                
            manifest_path = os.path.join(static_root, 'manifest.json')
            if os.path.isfile(manifest_path):
                from starlette.responses import FileResponse
                def _manifest():
                    return FileResponse(manifest_path, headers={'Access-Control-Allow-Origin': '*'})
                app.add_api_route('/manifest.json', _manifest, methods=['GET'])
                logger.info('Registered /manifest.json -> %s', manifest_path)
        except Exception:
            logger.exception('Errore montando static files')
    else:
        logger.warning('Nessuna cartella frontend trovata in %s — assicurati di aver eseguito il build', static_root)

    # --- Health endpoint (CORS aperto per l'iframe sandboxed) ---
    try:
        from starlette.responses import JSONResponse
        def _health():
            ollama_ok = False
            if check_ollama_health is not None and config is not None:
                try:
                    ollama_ok = bool(check_ollama_health(config))
                except Exception:
                    ollama_ok = False
            model_loaded = (config is not None and predict_model is not None)
            return JSONResponse(
                {'ollama': ollama_ok, 'model_loaded': model_loaded},
                headers={'Access-Control-Allow-Origin': '*'}
            )
        app.add_api_route('/api/health', _health, methods=['GET'])
        logger.info('Registered /api/health endpoint')

        async def _frontend_action(request: Request):
            return await _handle_frontend_action(request)

        app.add_api_route('/api/actions', _frontend_action, methods=['POST'])
        logger.info('Registered /api/actions endpoint')
    except Exception:
        logger.exception('Unable to register /api/health endpoint')


# =============================================================================
#  Endpoint HTTP per il frontend
# =============================================================================


async def _handle_frontend_action(request: Request) -> JSONResponse:
    """Endpoint HTTP usato dal frontend nella root / per optimize e route."""
    try:
        body = await request.json()
    except Exception:
        body = {}

    action = body.get('action')
    payload = body.get('payload') or {}
    response_payload = _handle_backend_request(action, payload)
    return JSONResponse(response_payload, headers={'Access-Control-Allow-Origin': '*'})


# =============================================================================
#  Poller (invocato dal timer dentro la pagina NiceGUI)
# =============================================================================
async def _poll_requests() -> None:
    """Legge la richiesta dall'iframe e risponde via postMessage."""
    try:
        req = await ui.run_javascript('return window.__ai_router_request__ || null')
    except Exception:
        return

    if not req:
        return

    # Verifica token (se configurato)
    expected_token = os.getenv('AI_ROUTER_TOKEN', '')
    if expected_token:
        req_token = req.get('token') if isinstance(req, dict) else None
        if not req_token or not _consteq(str(req_token), expected_token):
            logger.warning('Richiesta non autorizzata (token mancante/non valido)')
            await ui.run_javascript('window.__ai_router_request__ = null')
            return

    # Consuma la richiesta
    await ui.run_javascript('window.__ai_router_request__ = null')

    try:
        req_id = req.get('id')
        action = req.get('action')
        payload: dict[str, Any] = req.get('payload') or {}
    except Exception as e:
        logger.exception('Request malformed: %s', e)
        return

    logger.info('Ricevuta richiesta dal frontend: %s', action)
    response_payload = _handle_backend_request(action, payload)

    response = {'type': 'ai_router_response', 'id': req_id, 'payload': response_payload}

    # Invio risposta: window.__ai_router_dispatch__ riceve l'oggetto come argomento
    try:
        await ui.run_javascript('window.__ai_router_dispatch__(arguments[0])', response)
        logger.info('Risposta inviata al frontend (id=%s)', req_id)
    except Exception:
        logger.exception('Impossibile inviare risposta al frontend')


# =============================================================================
#  Pagina principale NiceGUI (contiene iframe + timer)
# =============================================================================
@ui.page('/')
def main_page():
    """Reindirizza la root alla SPA frontend servita da /frontend/index.html."""
    ui.add_head_html('''
        <meta http-equiv="refresh" content="0; url=/frontend/index.html" />
        <script>window.location.replace('/frontend/index.html');</script>
        <style>body{margin:0;font-family:sans-serif;}</style>
    ''')
    ui.label('Redirecting to the AI Router...')


# =============================================================================
#  Inizializzazione e avvio
# =============================================================================
def run(port: int = 7860) -> None:
    """Avvia l'app NiceGUI (modelli ML lazy, pagine UI, static mount)."""
    logger.info('Avvio NiceGUI orchestrator sulla porta %s', port)
    global config, model_cache, metrics_collector
    global predict_model, predict_with_pipeline, improve_prompt_with_ollama, check_ollama_health

    # Inizializzazioni lazy (con guardia anti‑doppia)
    if config is None:
        try:
            config = Config()
        except Exception:
            logger.exception('Unable to load Config()')
            config = None

    if metrics_collector is None:
        try:
            from metrics import MetricsCollector as _MetricsCollector
            metrics_collector = _MetricsCollector()
        except Exception:
            metrics_collector = None

    if model_cache is None:
        try:
            from cache import ModelCache as _ModelCache
            model_cache = _ModelCache()
        except Exception:
            model_cache = None

    if predict_model is None or predict_with_pipeline is None:
        try:
            import predictor as _predictor_mod
            predict_model = getattr(_predictor_mod, 'predict_model', None)
            predict_with_pipeline = getattr(_predictor_mod, 'predict_with_pipeline', None)
            init_sem_routing = getattr(_predictor_mod, 'initialize_semantic_routing', None)
            if metrics_collector and hasattr(_predictor_mod, 'metrics_collector'):
                _predictor_mod.metrics_collector = metrics_collector

            already_initialized = (
                getattr(_predictor_mod, '_embedder', None) is not None
                and getattr(_predictor_mod, '_rules_engine', None) is not None
            )
            if init_sem_routing and config and not already_initialized:
                init_sem_routing(config)
                logger.info("✓ Semantic routing initialized")
            elif already_initialized:
                logger.info("✓ Semantic routing already initialized — skip")
        except Exception:
            logger.exception('Unable to import predictor')

    if improve_prompt_with_ollama is None or check_ollama_health is None:
        try:
            import ollama_service as _ollama_mod
            improve_prompt_with_ollama = getattr(_ollama_mod, 'improve_prompt_with_ollama', None)
            check_ollama_health = getattr(_ollama_mod, 'check_ollama_health', None)
        except Exception:
            logger.debug('ollama_service not available', exc_info=True)

    # --- AGGIUNTA MIDDLEWARE CORS GLOBALE ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Monta file statici e health endpoint (senza toccare la root NiceGUI)
    _setup_static_and_health()

    # Avvia il server (la pagina main_page è già registrata via @ui.page)
    try:
        ui.run(port=port, reload=False)
    except TypeError:
        ui.run(port=port)


if __name__ == '__main__':
    run(7860)