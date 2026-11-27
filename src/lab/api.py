"""Étape 6 (jour 2) : exposer le graphe en API FastAPI.

Lancer : uv run uvicorn lab.api:app --reload

Consignes :
1. Modèles Pydantic : AskRequest (question, team, thread_id) et AskResponse
   (answer, citations, thread_id).
2. POST /ask : invoque le graphe de l'étape 5 avec le thread_id, renvoie AskResponse.
3. POST /ask/stream : même chose en streaming (StreamingResponse ou Server-Sent Events).
4. GET /health : vérifie la connexion à la base.
5. Gérez les erreurs : modèle indisponible (503), question vide (422 automatique).

Terminé quand : `curl -X POST localhost:8000/ask -H "content-type: application/json"
-d '{"question": "...", "team": "...", "thread_id": "t1"}'` renvoie réponse + citations,
et une deuxième question dans le même thread garde le contexte.
"""

from fastapi import FastAPI

app = FastAPI(title="rag-agent-lab")

# TODO : modèles Pydantic et routes
