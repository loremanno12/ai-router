"""Risorse distribuite con il programma, indipendenti dalla directory corrente."""
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
BASE_DIR = PACKAGE.parent
RESOURCES = PACKAGE / "resources"
READER_DIR = RESOURCES / "reader"    # il modello che legge i prompt
SPELLER_DIR = RESOURCES / "speller"  # il modello e il vocabolario che correggono i refusi
FRONTEND_BUILD = BASE_DIR / "frontend" / "dist"
