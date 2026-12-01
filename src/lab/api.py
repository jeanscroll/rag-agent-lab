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

Étape 10 : l'identité ne vient plus du corps de la requête mais de l'en-tête X-User-Id
(simulation d'Entra ID). Le champ `team` est ignoré : les droits viennent de l'utilisateur,
et la recherche passe par Azure AI Search (security trimming).

Ajout hors consigne : POST /ask/resume. Quand l'escalade est en pause (étape 5), le thread
attend une confirmation : sans cette route, il ne peut jamais être repris via l'API.

Limites connues :
- La mémoire des threads (InMemorySaver) vit dans le processus : un seul worker uvicorn,
  et elle disparaît au redémarrage. Le checkpointer Postgres est le bonus de l'étape 5.
- Les citations sont celles du dernier passage par l'outil de recherche.
- X-User-Id est une simulation : en production, l'identité vient d'un jeton signé (OAuth / Entra).
"""

import json
import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated, Literal

import httpx
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.messages import HumanMessage
from langfuse.langchain import CallbackHandler
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from lab import auth
from lab.auth import AuthError, Identity
from lab.config import settings
from lab.step5_graph import build_graph
from lab.step10_ai_search import USER_GROUPS

app = FastAPI(title="rag-agent-lab")

# Erreurs qui signifient « modèle ou réseau indisponible » : elles deviennent des 503.
MODEL_UNAVAILABLE = (httpx.HTTPError, TimeoutError, ConnectionError)
MSG_UNAVAILABLE = "Modèle indisponible, réessayez plus tard."
MSG_CONFIRMATION = (
    "Confirmation requise avant transmission à un humain. "
    "Répondez « oui » ou « non » via POST /ask/resume."
)


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = Field(default=None, max_length=100)


class ResumeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    thread_id: str = Field(min_length=1, max_length=100)
    decision: str = Field(min_length=1, max_length=20)  # « oui » ou « non »


class Citation(BaseModel):
    source: str
    page: int


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    thread_id: str
    status: Literal["done", "awaiting_confirmation"] = "done"


@lru_cache(maxsize=1)
def get_graph():
    """Construit le graphe une seule fois par processus (sa mémoire est locale à ce processus)."""
    return build_graph()


MSG_AUTH_REQUIRED = "Authentification requise."
_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    # Message générique : l'appelant ne doit pas savoir pourquoi son jeton est refusé.
    return HTTPException(
        status_code=401, detail=MSG_AUTH_REQUIRED, headers={"WWW-Authenticate": "Bearer"}
    )


def current_identity(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    x_user_id: str | None = Header(default=None),
) -> Identity:
    """Identité de la requête.

    AUTH_MODE=entra : jeton Bearer Entra ID, vérifié ; les équipes viennent du jeton.
    AUTH_MODE=simulated : en-tête X-User-Id, contre la table USER_GROUPS (CI, évaluation).
    """
    if settings.auth_mode == "entra":
        if credentials is None:
            raise _unauthorized()
        try:
            return auth.verify_token(credentials.credentials)
        except AuthError as e:
            raise _unauthorized() from e
    if not x_user_id or x_user_id not in USER_GROUPS:
        raise _unauthorized()
    return Identity(user_id=x_user_id, name=x_user_id, groups=list(USER_GROUPS[x_user_id]))


# Dépendance des routes : l'identité vérifiée de la requête (Annotated, sans appel dans la signature).
CurrentIdentity = Annotated[Identity, Depends(current_identity)]


def _inputs(question: str, identity: Identity) -> dict:
    """Entrée du graphe : l'utilisateur et ses équipes viennent du jeton, jamais du corps."""
    return {
        "messages": [HumanMessage(question)],
        "user_id": identity.user_id,
        "groups": identity.groups,
        "citations": [],
    }


def _config(thread_id: str) -> dict:
    return {
        "configurable": {"thread_id": thread_id},
        "callbacks": [CallbackHandler()],
    }


def _state_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _check_owner(graph, thread_id: str, user_id: str) -> None:
    """Un thread n'est utilisable que par l'utilisateur qui l'a créé."""
    owner = graph.get_state(_state_config(thread_id)).values.get("user_id")
    if owner and owner != user_id:
        raise HTTPException(status_code=403, detail="Ce thread appartient à un autre utilisateur.")


def _awaiting(graph, thread_id: str) -> bool:
    """Vrai si le thread est en pause, en attente de la confirmation d'une escalade."""
    return len(graph.get_state(_state_config(thread_id)).interrupts) > 0


def _dedupe(citations: list[dict]) -> list[Citation]:
    result: list[Citation] = []
    for c in citations:
        citation = Citation(**c)
        if citation not in result:
            result.append(citation)
    return result


def _to_response(graph, thread_id: str, values: dict) -> AskResponse:
    if _awaiting(graph, thread_id):
        return AskResponse(
            answer=MSG_CONFIRMATION,
            thread_id=thread_id,
            status="awaiting_confirmation",
        )
    last = values["messages"][-1]
    return AskResponse(
        answer=str(last.content),
        citations=_dedupe(values.get("citations", [])),
        thread_id=thread_id,
    )


def _call_model(fn):
    """Exécute un appel au graphe et traduit une panne du modèle en 503."""
    try:
        return fn()
    except MODEL_UNAVAILABLE as e:
        raise HTTPException(status_code=503, detail=MSG_UNAVAILABLE) from e


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _summarize(node: str, values) -> dict:
    """Résumé lisible d'une étape du graphe, pour le flux SSE."""
    if node == "agent":
        message = values["messages"][-1]
        if message.tool_calls:
            return {"node": node, "tool_calls": [c["name"] for c in message.tool_calls]}
        return {"node": node, "text": message.content}
    if node == "tools":
        return {"node": node, "results": [m.content for m in values["messages"]]}
    return {"node": node}


@app.get("/health")
def health() -> dict:
    dsn = settings.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(dsn, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as e:
        raise HTTPException(status_code=503, detail="Base de données injoignable.") from e
    return {"status": "ok", "database": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, identity: CurrentIdentity) -> AskResponse:
    graph = get_graph()
    thread_id = req.thread_id or uuid.uuid4().hex
    _check_owner(graph, thread_id, identity.user_id)
    inputs = _inputs(req.question, identity)
    result = _call_model(lambda: graph.invoke(inputs, _config(thread_id)))
    return _to_response(graph, thread_id, result)


@app.post("/ask/resume", response_model=AskResponse)
def resume(req: ResumeRequest, identity: CurrentIdentity) -> AskResponse:
    graph = get_graph()
    _check_owner(graph, req.thread_id, identity.user_id)
    if not _awaiting(graph, req.thread_id):
        raise HTTPException(status_code=409, detail="Aucune confirmation en attente pour ce thread.")
    # Les droits sont relus à chaque requête : une reprise n'utilise pas les équipes d'il y a une heure.
    graph.update_state(_state_config(req.thread_id), {"groups": identity.groups})
    result = _call_model(lambda: graph.invoke(Command(resume=req.decision), _config(req.thread_id)))
    return _to_response(graph, req.thread_id, result)


@app.post("/ask/stream")
def ask_stream(req: AskRequest, identity: CurrentIdentity) -> StreamingResponse:
    graph = get_graph()
    thread_id = req.thread_id or uuid.uuid4().hex
    _check_owner(graph, thread_id, identity.user_id)
    inputs = _inputs(req.question, identity)

    def events() -> Iterator[str]:
        try:
            for update in graph.stream(inputs, _config(thread_id), stream_mode="updates"):
                for node, values in update.items():
                    yield _sse(node, _summarize(node, values))
            state = graph.get_state(_state_config(thread_id))
            final = _to_response(graph, thread_id, state.values)
            yield _sse("done", final.model_dump())
        except MODEL_UNAVAILABLE:
            # Le statut HTTP (200) est déjà envoyé : l'erreur passe par un événement.
            yield _sse("error", {"detail": MSG_UNAVAILABLE})

    return StreamingResponse(events(), media_type="text/event-stream")
