"""Bloc 4, étape 15 : même évaluation, sur l'agent ADK (Gemini + Vertex AI Search).

Consignes :
1. Factorisez ce qui est commun avec tests/test_eval.py (chargement des questions, Result,
   juge, moyennes, tableau, seuils) dans src/lab/eval_common.py ; test_eval.py doit rester vert.
2. run_agent(question, user_id) : Runner + InMemorySessionService, une session neuve par
   question, user_id = TEAM_USER[team] (table de l'étape 10). Récupérez :
   - le texte final (event.is_final_response()) ;
   - les passages renvoyés par search_docs (événements de réponse d'outil :
     event.get_function_responses()).
3. Sources = passages réellement cités [n] dans la réponse, résolus par le code à partir des
   passages renvoyés (comme l'étape 3 : citations contrôlées par le code). Numéro hors plage =
   citation inventée, ignorée (c'est le kata parse_citations).
4. Mêmes 4 critères, mêmes seuils. Le juge reste get_judge_model() (Mistral) : on compare les
   agents, pas les juges. Le juge reçoit les passages renvoyés par search_docs.
5. Mesurez la latence par question et remplissez le tableau comparatif de docs/GCP.md.
6. Bonus : adk eval. Dans adk web, onglet Eval, enregistrez 5 conversations comme cas de test
   (fichier *.evalset.json dans agents/rag_agent/), puis
   `uv run adk eval agents/rag_agent agents/rag_agent/<fichier>.evalset.json --print_detailed_results` :
   ADK vérifie aussi la trajectoire (le bon outil appelé avec les bons arguments).
   Que mesure adk eval que votre test ne mesure pas, et inversement ?

Ce test ne tourne que si RUN_GCP_EVAL=1 : la CI GitHub n'a pas d'identifiants Google.
(Bonus : fédération d'identité de charge de travail GitHub -> GCP, sans clé, pour l'y ajouter.)

Lancer (PowerShell) : $env:RUN_GCP_EVAL=1; uv run pytest tests/test_eval_gcp.py -s
"""

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_GCP_EVAL") != "1",
    reason="évaluation GCP désactivée (RUN_GCP_EVAL=1 pour la lancer)",
)


def test_eval_gcp() -> None:
    raise NotImplementedError("Étape 15 : voir les consignes en tête de fichier.")
