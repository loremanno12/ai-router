"""
NiceGUI orchestrator: serve la SPA frontend e fa da bridge HTTP tra il
frontend e i moduli Python (predictor, ollama_service).

- monta i file statici in `/frontend` (build Vite)
- la pagina principale `/` reindirizza alla SPA
- endpoint `/api/health` per verifica stato Ollama/modello
- endpoint `/api/actions` per optimize/route (con verifica token)
"""
import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import json
import logging
import os
import hmac
from typing import Any, Optional

from nicegui import ui, app
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from config import Config

# Lazy-loaded heavy components (inizializzati in `run()`)
ModelCache = None
predict_model = None
predict_with_pipeline = None
improve_prompt_with_ollama = None
check_ollama_health = None
MetricsCollector = None

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Origine consentita per CORS. Default same-origin; configurabile via env.
_ALLOWED_ORIGIN = os.getenv('AI_ROUTER_ORIGIN', 'http://localhost:7860')
# Token di autenticazione per /api/actions. Se vuoto, auth disattivata.
_API_TOKEN: Optional[str] = os.getenv('AI_ROUTER_TOKEN') or None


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
        response_payload = {'success': False, 'error': 'Errore interno del server'}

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
    
    # --- Definizione classe custom per header CORS su file statici ---
    try:
        from starlette.staticfiles import StaticFiles
        
        class CORSStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                response = await super().get_response(path, scope)
                response.headers['Access-Control-Allow-Origin'] = _ALLOWED_ORIGIN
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
                    return FileResponse(manifest_path, headers={'Access-Control-Allow-Origin': _ALLOWED_ORIGIN})
                app.add_api_route('/manifest.json', _manifest, methods=['GET'])
                logger.info('Registered /manifest.json -> %s', manifest_path)
        except Exception:
            logger.exception('Errore montando static files')
    else:
        logger.warning('Nessuna cartella frontend trovata in %s — assicurati di aver eseguito il build', static_root)

    # --- Health endpoint ---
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
                headers={'Access-Control-Allow-Origin': _ALLOWED_ORIGIN}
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


def _verify_token(request: Request) -> bool:
    """Verifica il token di autenticazione se configurato."""
    if not _API_TOKEN:
        return True
    token = request.headers.get('X-AI-Router-Token', '')
    return bool(token) and _consteq(token, _API_TOKEN)


async def _handle_frontend_action(request: Request) -> JSONResponse:
    """Endpoint HTTP usato dal frontend per optimize e route."""
    if not _verify_token(request):
        return JSONResponse(
            {'success': False, 'error': 'unauthorized'},
            status_code=401,
            headers={'Access-Control-Allow-Origin': _ALLOWED_ORIGIN},
        )

    try:
        body = await request.json()
    except Exception:
        body = {}

    action = body.get('action')
    payload = body.get('payload') or {}
    response_payload = _handle_backend_request(action, payload)
    return JSONResponse(response_payload, headers={'Access-Control-Allow-Origin': _ALLOWED_ORIGIN})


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
            if model_cache is not None and hasattr(_predictor_mod, 'model_cache'):
                _predictor_mod.model_cache = model_cache

            already_initialized = (
                getattr(_predictor_mod, '_embedder', None) is not None
                and getattr(_predictor_mod, '_rules_engine', None) is not None
            )
            if init_sem_routing and config and not already_initialized:
                init_sem_routing(config, model_cache)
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

    # --- MIDDLEWARE CORS GLOBALE (origine ristretta) ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[_ALLOWED_ORIGIN],
        allow_credentials=False,
        allow_methods=['POST', 'GET', 'OPTIONS'],
        allow_headers=['Content-Type', 'X-AI-Router-Token'],
    )

    # Monta file statici e health endpoint (senza toccare la root NiceGUI)
    _setup_static_and_health()

    # Avvia il server (la pagina main_page è già registrata via @ui.page)
    host = os.getenv('SERVER_HOST', '127.0.0.1')
    try:
        ui.run(host=host, port=port, reload=False)
    except TypeError:
        ui.run(port=port)


if __name__ == '__main__':
    run(7860)