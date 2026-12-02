"""Bloc 7, étape 25 : même évaluation, sur le runtime maison (claude_runtime), pour deux modèles.

Consignes : docs/CLAUDE_RUNTIME.md, section « Étape 25 ».
- Réutilisez test_eval (questions, juge, seuils, moyennes), comme tests/test_eval_gcp.py.
- Pour chaque modèle (MODEL_MAIN, MODEL_CHEAP) : la réponse vient de claude_runtime.run,
  l'identité de TEAM_USER[team] et de ses groupes, et le RunResult donne passages, appels
  d'outils, tokens et coût.
- Ajoutez deux mesures : la trajectoire (bon outil, arguments limités à `question`) et le coût
  par réponse correcte.

Ce test ne tourne que si RUN_CLAUDE_EVAL=1 : la CI GitHub n'a pas de clé Anthropic, et chaque
run coûte de l'argent. Notez le coût réel avant de relancer.

Lancer (PowerShell) : $env:RUN_CLAUDE_EVAL=1; uv run pytest tests/test_eval_claude.py -s
"""

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_CLAUDE_EVAL") != "1",
    reason="évaluation Claude désactivée (RUN_CLAUDE_EVAL=1 pour la lancer)",
)


def test_a_ecrire() -> None:
    """À remplacer par l'évaluation de l'étape 25."""
    pytest.fail("Étape 25 : évaluation à écrire (voir les consignes en tête de fichier)")
