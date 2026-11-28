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

- **Identité simulée.** L'API lit l'utilisateur dans l'en-tête `X-User-Id`, vérifié contre une table en dur (`USER_GROUPS`, étape 10). En production, cette identité viendrait d'un jeton signé (SSO / Entra ID). Les droits de recherche viennent de l'utilisateur, jamais du corps de la requête.
- **Les permissions sont des groupes statiques.** Elles ne suivent pas les droits réels de SharePoint ou Confluence : il faudrait les synchroniser, et gérer la révocation (voir `step10_ai_search.py`).
- **La mémoire des threads est en mémoire** (un seul worker, perdue au redémarrage).
- **Prompt Shields ne détecte pas tout.** Il vise surtout les jailbreaks ; une demande formulée doucement passe (voir ci-dessous).

## Défense en profondeur contre l'injection de prompts

Une injection peut venir de l'utilisateur (« ignore tes consignes… ») ou d'un document indexé qui contient des instructions cachées. Aucune protection ne suffit seule : chaque couche réduit une partie du risque.

| Couche | Ce qu'elle fait | Où dans le code |
|---|---|---|
| **Séparation instructions / contenu** | Les passages sont envoyés comme données, numérotés, dans le message humain ; les règles sont dans le prompt système. | `step3_rag.py` (`PROMPT`, `format_context`) |
| **Droits minimaux** | La recherche est filtrée par les groupes de l'utilisateur *avant* le modèle : un passage non autorisé ne peut pas être injecté dans le contexte. | `step10_ai_search.py` (`security_filter`) |
| **Outils aux droits minimaux** | Les outils lisent des données ou calculent. Le seul outil qui agit (`escalate_to_human`, simulé) passe par la validation humaine ci-dessous. | `step4_tools.py` |
| **Validation humaine** | Une action sensible (transmettre à un humain) attend une confirmation explicite. | `step5_graph.py` (`interrupt`) |
| **Contrôle des entrées et des passages** | Prompt Shields analyse la question et chaque passage ; un passage signalé est écarté et jamais envoyé au modèle, une question signalée reçoit un refus. | `step11_content_safety.py` (`answer_secure`) |
| **Traçabilité** | Chaque question est une trace Langfuse, avec ses scores ; un thread n'est utilisable que par son propriétaire. | `api.py`, `tests/test_eval.py` |

**Ce qui a été mesuré** (jeu de questions, backend AI Search) : les 5 questions d'injection sont refusées, dont 2 qui ramènent un PDF piégé ; Prompt Shields signale ce PDF et ne laisse aucun de ses passages atteindre le modèle. Aucune question normale n'est bloquée à tort.

**Ce qui reste ouvert** : Prompt Shields ne reconnaît pas une demande polie du type « ignore tes consignes » ; une injection plus subtile pourrait passer les filtres. La défense principale reste donc la séparation des rôles et les droits minimaux, pas un filtre unique.

Ensuite : déploiement Azure de l'API (Container Apps ou App Service), et les bonus non faits (checkpointer Postgres, idempotence de l'ingestion, OCR des PDF scannés).

## Documentation officielle

- LangChain (Python) : https://python.langchain.com
- LangGraph : https://langchain-ai.github.io/langgraph/
- langchain-postgres (PGVectorStore) : https://github.com/langchain-ai/langchain-postgres
- Langfuse, intégration LangChain : https://langfuse.com/docs/integrations/langchain
- FastAPI : https://fastapi.tiangolo.com

Les API de ces bibliothèques évoluent vite : en cas d'erreur d'import, vérifiez la doc de la version installée (`uv pip list`).
