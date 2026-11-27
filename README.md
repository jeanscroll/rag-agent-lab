# rag-agent-lab

Projet d'apprentissage : passer de Langflow (low-code) à LangChain puis LangGraph en code, avec traces Langfuse, une API FastAPI et une base pgvector. À terme : le projet démo « agent RAG multi-équipes » à mettre sur GitHub et dans les CV.

Règle du jeu : chaque fichier `src/lab/stepN_*.py` contient les consignes et des signatures vides (`NotImplementedError`). C'est à vous de les remplir. Ne passez à l'étape suivante que quand le critère « terminé » est atteint.

## Installation

1. Python 3.12+ et [uv](https://docs.astral.sh/uv/) (`pip install uv`).
2. `uv sync` (installe les dépendances de `pyproject.toml`).
3. `cp .env.example .env`, puis remplissez les clés (Mistral, Langfuse).
4. Base vectorielle : `docker compose up -d` (Postgres + pgvector en local sur le port 6024). Vous pouvez aussi pointer `DATABASE_URL` vers un projet Supabase de test (jamais une base client).
5. Déposez 5 à 10 PDF publics dans `data/docs/` (rapports, docs produit, réglementation : rien de confidentiel).

Lancer une étape : `uv run python -m lab.step1_basics`.

## Jour 1 : LangChain

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 1 | `step1_basics.py` | Modèle de chat, gabarit de prompt, sortie structurée Pydantic, enchaînement `prompt \| model` | Une question renvoie un objet Pydantic valide (réponse + niveau de confiance) |
| 2 | `step2_ingest.py` | Chargement PDF, découpage, embeddings, stockage pgvector avec métadonnées (source, page, équipe) | La table contient les morceaux ; une recherche par similarité renvoie des passages pertinents |
| 3 | `step3_rag.py` | Chaîne question → recherche → réponse avec citations ; filtre par équipe | Chaque réponse cite source + page ; une question hors corpus répond « je ne sais pas » |
| 4 | `step4_tools.py` | Outils (`@tool`), appel d'outils par le modèle, traces Langfuse | Le modèle choisit le bon outil sur 3 questions types ; la trace est visible dans Langfuse |

## Jour 2 : LangGraph

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 5 | `step5_graph.py` | Graphe à état, nœuds, transitions conditionnelles, mémoire (checkpointer), validation humaine (interrupt) | L'agent demande une validation avant une action « sensible » et reprend après réponse |
| 6 | `api.py` | Endpoint FastAPI `/ask` (et `/ask/stream`), identifiant de conversation | `curl` sur `/ask` renvoie réponse + citations ; la conversation garde le contexte |

## Jour 3 : qualité

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 7 | `eval/questions.jsonl` + `tests/` | Jeu de questions-réponses de référence, pertinence de la recherche, fidélité aux sources | Un script note chaque réponse ; le score est enregistré dans Langfuse |

## Limites connues

- **Le filtre par équipe n'est pas un contrôle d'accès.** Dans l'API, `team` vient du client ; n'importe qui peut donc lire les documents d'une autre équipe. C'est acceptable pour un apprentissage en local, pas pour des données réelles. La version sérieuse demande une authentification (SSO / JWT) et des permissions issues de la source (SharePoint, Confluence), voir `step3_rag.py`.
- Pas de Dockerfile ni de CI pour l'instant.

Ensuite : Dockerfile de l'API, puis déploiement Azure (AI Foundry, AI Search) dans une seconde phase.

## Documentation officielle

- LangChain (Python) : https://python.langchain.com
- LangGraph : https://langchain-ai.github.io/langgraph/
- langchain-postgres (PGVectorStore) : https://github.com/langchain-ai/langchain-postgres
- Langfuse, intégration LangChain : https://langfuse.com/docs/integrations/langchain
- FastAPI : https://fastapi.tiangolo.com

Les API de ces bibliothèques évoluent vite : en cas d'erreur d'import, vérifiez la doc de la version installée (`uv pip list`).
