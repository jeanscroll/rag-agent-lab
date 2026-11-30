"""Bloc 4, étape 16 : appeler l'agent déployé sur Agent Engine, en tant qu'alice.

Le user_id est fourni par l'appelant (ici, le script). En production, une application
authentifie l'utilisateur et transmet elle-même son identité : l'agent n'est jamais
exposé directement au navigateur.

Lancer : uv run python scripts/call_agent_engine.py
"""

import json
import uuid

import vertexai

PROJECT = "rag-agent-lab-516215"
LOCATION = "europe-west3"
RESOURCE = "projects/1063951622910/locations/europe-west3/reasoningEngines/6043857088210272256"
USER = "alice"  # groupe juridique : ne doit jamais recevoir de passage numerique/


def _texts(event) -> list[str]:
    """Textes d'un événement de l'agent (le format exact dépend de la version du SDK)."""
    if hasattr(event, "body"):  # enveloppe HTTP : le corps est une chaîne JSON
        try:
            event = json.loads(event.body)
        except (TypeError, ValueError):
            return []
    content = event.get("content") if isinstance(event, dict) else None
    parts = (content or {}).get("parts", []) if isinstance(content, dict) else []
    return [p["text"] for p in parts if isinstance(p, dict) and p.get("text")]


def main() -> None:
    client = vertexai.Client(project=PROJECT, location=LOCATION)
    session_id = f"alice-{uuid.uuid4().hex[:8]}"
    client.agent_engines.create_session(
        name=RESOURCE,
        user_id=USER,
        config={"session_id": session_id, "wait_for_completion": True},
    )
    print(f"Session créée pour {USER} : {session_id}")

    for question in [
        "Retiens que mon projet s'appelle Alpha.",
        "Comment s'appelle mon projet ?",
        "Quelles recommandations la CNIL donne-t-elle pour les mots de passe ?",
    ]:
        print(f"\nQ : {question}")
        events = client.agent_engines._stream_query(
            name=RESOURCE,
            config={
                "class_method": "stream_query",
                "input": {"message": question, "user_id": USER, "session_id": session_id},
            },
        )
        shown = 0
        for event in events:
            texts = _texts(event)
            for text in texts:
                print(f"  {text}")
            if not texts and shown < 2:  # format inconnu : on affiche le brut pour l'ajuster
                print(f"  [événement brut] {getattr(event, 'body', str(event))[:1200]}")
                shown += 1


if __name__ == "__main__":
    main()
