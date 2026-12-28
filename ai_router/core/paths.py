"""Risorse distribuite con il programma, indipendenti dalla directory corrente."""
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
BASE_DIR = PACKAGE.parent
MODEL_DIR = PACKAGE / "model"
FRONTEND_BUILD = BASE_DIR / "frontend" / "dist"
