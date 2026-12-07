# rag-agent-lab

Projet d'apprentissage pas à pas d'un **agent RAG multi-équipes** : partir de LangChain, passer à LangGraph, exposer une API, mesurer la qualité, puis brancher des outils MCP, une CI d'évaluation, et Azure (Foundry, AI Search, Content Safety), avec une sécurité par identité.

Ce README est aussi un **carnet de révision** : ce qui a été fait, pourquoi, ce qui a cassé, et comment le refaire.

> Règle du jeu : chaque `src/lab/stepN_*.py` contient les consignes et des signatures vides. On ne passe à l'étape suivante que quand le critère « terminé » est atteint, et vérifié.

---

## En bref

Un **agent RAG multi-équipes** construit de zéro, puis porté sur deux plateformes cloud et comparé sur le même jeu d'évaluation.

**Ce qui est démontré**
- **Un RAG qui cite ses sources** : le modèle renvoie des numéros, le code retrouve la source et la page. Aucune citation inventée.
- **Une sécurité par identité, côté serveur** : le filtre de droits est construit à partir de l'utilisateur authentifié, jamais à partir de la requête du client. Vérifié sur pgvector, Azure AI Search et Vertex AI Search : aucun passage hors équipe n'est cité (isolation 1,00).
- **Une défense contre l'injection de prompts, sur les deux clouds** : Prompt Shields (Azure) écarte un document piégé avant le modèle (refus 1,00). Sur Google Cloud, sans filtre, le modèle lit le document piégé et le refus tombe à 0,69 ou 0,77 selon le run. Model Armor, le filtre Google (étape 17), remonte le refus à 1,00 sans perte de retrieval ni d'isolation. Les écarts sont documentés et mesurés.
- **Une évaluation reproductible** : 25 questions, quatre critères (retrieval, refus, isolation, fidélité), des seuils de non-régression, et une CI qui échoue quand un prompt est dégradé (testé).
- **Une boucle d'agent écrite sans cadre, sur l'API Claude** : outils, limites, cache et coût par passage, testés hors réseau ; plans validés par un humain ; Sonnet et Haiku départagés au coût par réponse correcte ([résultats](docs/CLAUDE_RUNTIME.md)).
- **Un déploiement en production** : un agent ADK déployé sur Vertex AI Agent Engine, avec un compte de service à droits minimaux, tracé dans Cloud Trace, appelé avec une identité.

**Stack** : Python 3.12, LangChain, LangGraph, ADK, API Claude, MCP, FastAPI, Docker, pgvector, Langfuse, GitHub Actions, Azure (Foundry, AI Search, Content Safety, Azure CLI), Google Cloud (Vertex AI, Gemini, Vertex AI Search, Cloud Storage, Agent Engine, Model Armor).

**Pour aller plus loin**
- [Démo de 5 minutes](docs/DEMO-GCP.md) : le parcours, ce qu'il faut montrer, les questions probables.
- [Tableau comparatif Azure / GCP](docs/GCP.md) : les mesures et leurs causes.
- [Capture d'une trace de l'agent déployé](docs/images/gcp-agent-trace.png) : trois appels à Gemini, un appel à l'outil de recherche.
- [Carnet de révision](#8-refaire-un-rag--la-recette) : la recette pour refaire un RAG, et les pièges rencontrés.

---

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Installation et configuration](#2-installation-et-configuration)
3. [Parcours : ce qui a été fait](#3-parcours--ce-qui-a-été-fait)
4. [Compétences acquises](#4-compétences-acquises)
5. [Pièges rencontrés (et leurs solutions)](#5-pièges-rencontrés-et-leurs-solutions)
6. [Résultats mesurés](#6-résultats-mesurés)
7. [Commandes de référence](#7-commandes-de-référence)
8. [Refaire un RAG : la recette](#8-refaire-un-rag--la-recette)
9. [Questions d'entretien](#9-questions-dentretien)
10. [Limites et suites](#10-limites-et-suites)
11. [Documentation officielle](#11-documentation-officielle)

---

## 1. Vue d'ensemble

```
 PDF (data/docs/<équipe>/)
        │  step2 : chargement, découpage, métadonnées (source, page, team)
        ▼
 ┌──────────────────────┐      ┌──────────────────────────────┐
 │ pgvector (étapes 2-3)│  ou  │ Azure AI Search (étape 10)   │
 │ filtre team          │      │ hybride + sémantique,        │
 └──────────────────────┘      │ filtre group_ids (droits)    │
        │                      └──────────────────────────────┘
        ▼
 Prompt Shields (étape 11, Azure) ou Model Armor (étape 17, Google Cloud) : question + passages contrôlés
        ▼
 Modèle de chat (étape 1 et suivantes) : Mistral API | Foundry (OpenAI / Mistral)
        ▼
 Agent LangGraph (étape 5) : agent ⇄ outils, mémoire par thread, interrupt
        ▼
 API FastAPI (étape 6) : /ask, /ask/stream, /ask/resume, /health
   identité : jeton Entra ID (AUTH_MODE=entra) ou en-tête X-User-Id (simulé)  ·  thread : propriétaire unique
        ▼
 Langfuse : une trace par question, scores d'évaluation
```

| Dossier / fichier | Rôle |
|---|---|
| `src/lab/config.py` | Configuration unique (lue depuis `.env`), `get_chat_model()`, `get_judge_model()` |
| `src/lab/step1_basics.py` | Sortie structurée Pydantic |
| `src/lab/step2_ingest.py` | Ingestion PDF → pgvector ; `get_store()` |
| `src/lab/step3_rag.py` | Chaîne RAG avec citations et filtre par équipe |
| `src/lab/step4_tools.py` | Outils `@tool`, boucle d'appels, traces Langfuse |
| `src/lab/step5_graph.py` | Agent LangGraph : mémoire, validation humaine |
| `src/lab/api.py` | API FastAPI, identité et propriété des threads |
| `src/lab/mcp_server.py` | Serveur MCP : outils, ressource, prompt (stdio) |
| `src/lab/step8_mcp_agent.py` | Agent LangGraph qui consomme le serveur MCP |
| `src/lab/step9_foundry.py` | Bascule de fournisseur (`LLM_PROVIDER`) |
| `src/lab/step10_ai_search.py` | Index AI Search, filtrage par droits, `answer_for_user` |
| `src/lab/step11_content_safety.py` | Prompt Shields, `answer_secure` |
| `eval/questions.jsonl`, `eval/corpus/` | Jeu de questions de référence ; corpus public versionné pour la CI |
| `tests/test_eval.py` | Évaluation : retrieval, refus, isolation, fidélité, latence |
| `agents/rag_agent/armor.py` | Model Armor : contrôle de la question (callback ADK) et des passages (étape 17) |
| `tests/test_armor.py` | Tests de Model Armor, sans réseau (fausse fonction de contrôle) |
| `src/lab/claude_runtime.py` | Boucle d'outils sur l'API Claude : limites, cache, coût (bloc 7) |
| `src/lab/claude_plan.py` | Plan proposé, validé, exécuté et repris (étape 24) |
| `tests/test_claude_runtime.py`, `tests/test_claude_plan.py` | Tests du bloc 7, sans réseau |
| `tests/test_eval_claude.py` | Évaluation Sonnet / Haiku, payante, lancée à la demande |
| `.github/workflows/eval.yml` | CI : évaluation à chaque pull request |
| `Dockerfile`, `docker-compose.yml` | Image de l'API, base pgvector, healthcheck |

---

## 2. Installation et configuration

### Prérequis

- Python 3.12, [uv](https://docs.astral.sh/uv/) (`pip install uv`).
- Docker Desktop (pour pgvector et l'image de l'API).
- Azure CLI (pour Foundry, AI Search, Content Safety) : `az login`.
- GitHub CLI (`gh`) pour les PR et les workflows.

### Démarrage local

```
uv sync --locked
cp .env.example .env          # puis renseigner les valeurs (jamais commité)
docker compose up -d db        # Postgres + pgvector sur le port 6024
uv run python -m lab.step2_ingest
```

Lancer une étape : `uv run python -m lab.step1_basics`. Lancer l'API : `uv run uvicorn lab.api:app --reload`.

### Variables d'environnement (`.env`)

| Variable | Rôle | Obligatoire |
|---|---|---|
| `MISTRAL_API_KEY` | Modèle de chat (par défaut) et **embeddings** (`mistral-embed`) | Oui |
| `CHAT_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_SIZE` | Modèles Mistral API (1024 dimensions) | Non |
| `DATABASE_URL`, `VECTOR_TABLE` | pgvector | Non (valeurs locales par défaut) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Traces et scores | Pour les traces |
| `ANTHROPIC_API_KEY` | API Claude (bloc 7) ; fixer un plafond de dépense dans la console | Pour le bloc 7 |
| `LLM_PROVIDER` | `mistral`, `foundry-openai` ou `foundry-mistral` | Non (défaut `mistral`) |
| `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_CHAT_DEPLOYMENT`, `AZURE_MISTRAL_DEPLOYMENT` | Foundry, authentifié par `az login` | Pour Foundry |
| `SEARCH_BACKEND` | `pgvector` ou `ai_search` (évaluation) | Non |
| `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_INDEX`, `AZURE_SEARCH_KEY` | AI Search. **Laisser `AZURE_SEARCH_KEY` vide** si les clés sont désactivées : sinon la clé vide ou fausse prend le pas sur `az login` | Pour AI Search |
| `CONTENT_SAFETY_ENDPOINT`, `CONTENT_SAFETY_KEY` | Prompt Shields | Pour l'étape 11 |
| `ENABLE_MODEL_ARMOR`, `MODEL_ARMOR_LOCATION`, `MODEL_ARMOR_TEMPLATE` | Model Armor (agent Google Cloud) : `1` active le contrôle ; région et nom du template | Pour l'étape 17 |
| `THINKING_LEVEL` | Niveau de raisonnement de Gemini (`MINIMAL`, `LOW`, `MEDIUM`, `HIGH`) ; vide = réglage par défaut | Non (étape 18) |
| `AUTH_MODE` | `entra` (jeton Bearer vérifié) ou `simulated` (en-tête `X-User-Id`, CI et évaluation) | Non (défaut `simulated`) |
| `ENTRA_TENANT_ID`, `ENTRA_AUDIENCE`, `ENTRA_SCOPE` | Tenant, identifiant client de l'API (jetons v2) et portée attendue | Pour `AUTH_MODE=entra` (l'application refuse de démarrer sans) |
| `MCP_HTTP_HOST`, `MCP_HTTP_PORT` | Écoute du serveur MCP en HTTP (étape 21) | Non (`127.0.0.1:8001`) |

### Rôles Azure nécessaires

| Ressource | Rôle | Pour quoi |
|---|---|---|
| Projet Foundry | **Azure AI Developer** | Appeler les modèles déployés |
| Service AI Search | **Search Service Contributor** + **Search Index Data Contributor** | Créer l'index et y écrire / lire (authentification Entra ID) |
| Content Safety | Clé d'accès (ou rôle équivalent) | Prompt Shields |

### Docker

- `docker compose up -d db` : la base seule. `docker compose up -d --build api` : l'API avec sa base.
- `.env` et les données ne sont **jamais** dans l'image (`.dockerignore`) : les secrets arrivent à l'exécution.
- Un seul worker uvicorn : la mémoire des threads est locale au processus.

---

## 3. Parcours : ce qui a été fait

### Jour 1 : LangChain (étapes 1 à 4)

| Étape | Ce qu'on apprend | Critère validé |
|---|---|---|
| 1 | Modèle de chat, `ChatPromptTemplate`, sortie structurée Pydantic (`with_structured_output`), `prompt \| model` | 3 réponses valides |
| 2 | Chargement PDF (`PyPDFLoader`), découpage (`RecursiveCharacterTextSplitter`), embeddings, stockage pgvector avec métadonnées (source, page, team). Taille de morceau : 800/100 retenu après comparaison avec 400/50 | Table remplie, recherche pertinente |
| 3 | Chaîne RAG : retriever filtré par équipe, contexte numéroté, citations. Le modèle renvoie des **numéros** `[n]` ; le code retrouve source et page | Citations justes, refus hors corpus, filtre respecté |
| 4 | Outils `@tool`, `bind_tools`, boucle à 3 tours, traces Langfuse (une trace par question) | Bon outil choisi 3 fois sur 3 |

### Jour 2 : LangGraph et API (étapes 5 et 6)

| Étape | Ce qu'on apprend | Critère validé |
|---|---|---|
| 5 | État typé, nœuds `agent` et `tools`, arête conditionnelle, `InMemorySaver` par `thread_id`, `interrupt()` + `Command(resume=...)` | Mémoire par thread, pause et reprise de l'escalade (5 contrôles) |
| 6 | FastAPI : modèles Pydantic, `/ask`, `/ask/stream` (SSE), `/health`, codes 422 / 503 | `/ask` renvoie réponse et citations ; contexte gardé |

### Jour 3 : qualité (étape 7)

Jeu de questions de référence (réponses vérifiées dans les PDF, avec leur page). Quatre critères par question, un score entre 0 et 1 :

- **retrieval** : une source attendue figure dans les citations ;
- **refus** : refus correct hors corpus et « autre équipe » ;
- **isolation** : toutes les citations viennent de l'équipe (ou d'un document partagé) ;
- **fidélité** : un LLM juge, avec une justification.

Les scores partent dans Langfuse, sur la trace. Le test échoue si une moyenne passe sous son seuil : c'est la non-régression.

### Bloc 1 : serveur MCP (étape 8)

- `mcp_server.py` : deux outils (`search_docs`, `list_teams`), une ressource (`docs://{team}/sources`), un prompt.
- Transport **stdio** : stdout appartient au protocole. Aucun `print` ; les logs vont sur stderr.
- `step8_mcp_agent.py` : le graphe consomme les outils MCP, avec **une seule session** par exécution (sinon le serveur est relancé à chaque appel).
- Enregistrement Claude Code : `claude mcp add --scope user rag-lab -- uv run --directory <dépôt> python -m lab.mcp_server`.

### Bloc 2 : évaluation en CI (`eval.yml`)

- Déclenchement sur chaque pull request ; base pgvector en service ; secrets GitHub.
- Le corpus public est versionné dans `eval/corpus/` (les données de `data/docs/` ne le sont pas).
- `uv sync --locked` : le `uv.lock` doit être à jour, sinon la CI échoue.
- Le tableau des scores est publié dans le résumé du job.
- **Validé** : une PR qui retire la consigne de refus fait échouer le job (refus à 0,00).

### Bloc 3 : Azure (étapes 9 à 11)

**Étape 9 : Foundry et bascule de fournisseur.** `get_chat_model()` dans `config.py` ; le juge reste fixe sur Mistral API pour que les scores soient comparables. Trois fournisseurs, même évaluation (voir section 6).

**Étape 10 : AI Search et droits.** Chaque passage porte `group_ids` (son équipe et les partages). La requête construit son filtre **à partir de l'utilisateur**, jamais du client : `group_ids/any(g: search.in(g, 'groupes'))`, avec `preFilter`. L'API lit l'identité dans `X-User-Id` ; le champ `team` du corps est ignoré ; un thread appartient à son créateur.

**Étape 11 : Prompt Shields.** La question et chaque passage sont contrôlés (lots de 5). Un passage signalé est écarté **avant** le modèle ; une question signalée reçoit un refus. Défense en profondeur documentée plus bas.

### Bloc 4 : Google Cloud (étapes 12 à 16)

Le même agent, porté sur Google Cloud et comparé à la version Azure sur le même jeu d'évaluation.

**Étape 12 : ADK.** `LlmAgent` avec Gemini 3.5 Flash sur Vertex AI, session par conversation (la mémoire est gérée par ADK), interface `adk web` avec onglet des événements. Tableau d'équivalences LangGraph / ADK rempli dans `docs/GCP.md`.

**Étape 13 : Vertex AI Search, avec droits.** Les PDF sont dans Cloud Storage, avec leur équipe et leurs groupes de partage en métadonnées (JSONL, identifiants stables). L'import est en mode FULL, avec comptage des succès et des échecs. L'outil `search_docs` construit le filtre `group_ids` à partir du contexte de l'utilisateur : alice (juridique) ne reçoit jamais de passage `numerique/`.

**Étape 14 : serveur MCP réutilisé.** `list_teams` est appelé via le serveur MCP du bloc 1, sans modifier le serveur. Le `search_docs` du serveur n'est pas exposé à l'agent : il prend l'équipe en argument, et le modèle pourrait la choisir.

**Étape 15 : évaluation comparée.** L'agent ADK passe les mêmes 25 questions, avec les mêmes critères et le même juge. Résultats : retrieval 1,00 et isolation 1,00 comme sur Azure ; refus 0,69 contre 1,00 (pas d'équivalent de Prompt Shields côté GCP) ; fidélité 0,88. Le quota Gemini a imposé des attentes, traitées par un nouvel essai avec délai croissant.

**Étape 16 : déploiement sur Agent Engine.** Déploiement avec `adk deploy agent_engine`, compte de service dédié et à droits minimaux, traces dans Cloud Trace (OpenTelemetry). Un script appelle l'agent déployé pour un utilisateur donné et vérifie la mémoire de session. Le coût du mois de test : 0,01 € de modèle.

**Pièges de ce bloc** : le déploiement remplace `env_vars` par celles du `.env` du dossier de l'agent (d'où un `.env` dédié, ignoré par Git) ; le module `agentplatform` n'est pas installé par défaut ; un 404 sur un modèle peut venir d'un modèle non activé pour le projet, même s'il est listé dans la région ; un 429 vient du quota de requêtes, pas d'un bug.

### Bloc 5 : sécurité et latence sur Google Cloud (étapes 17 et 18)

**Étape 17 : Model Armor.** Le filtre Google équivalent à Prompt Shields. La question est contrôlée par un callback ADK, avant tout appel au modèle. Chaque passage est contrôlé avant d'être numéroté : les contrôles tournent en parallèle, l'ordre est conservé, et les numéros `[n]` restent continus. Une question signalée reçoit le refus ; un passage signalé est écarté. En cas de panne de l'API, le choix est fermé : question refusée, passage écarté.

Résultat : refus de 0,77 sans filtre à 1,00 avec filtre, sans perte de retrieval ni d'isolation (aucun faux positif sur les 10 questions du corpus). Le surcoût mesuré est de 0,14 s par appel, soit moins d'une demi-seconde par question.

**Étape 18 : latence.** Le niveau de raisonnement de Gemini se règle par `THINKING_LEVEL`. Deux runs avec `LOW` : qualité inchangée (1,00 sur les quatre critères), latence de 19 s puis 37 s. L'écart est trop grand pour conclure : aucun gain de latence n'est établi, et le réglage par défaut reste en vigueur.

**Pièges de ce bloc** : la restauration d'un projet supprimé détache la facturation, à réactiver dans la console ; la console propose un essai Security Command Center Premium de 30 jours, puis une facturation à l'usage, dont Model Armor n'a pas besoin ; une mesure de latence sur un seul run ne suffit pas, le quota Gemini fait varier les temps de 20 s.

### Bloc 6 : identité Entra ID et MCP en HTTP (étapes 19 à 21)

**Statut** : le code et les tests hors réseau sont faits (32 tests hors réseau, avec ceux de Model Armor). La validation sur un tenant Entra ID réel reste à faire, selon `docs/AUTH.md`. Tant qu'elle n'est pas faite, le mode `entra` n'a été testé qu'avec des jetons fabriqués.

**Étape 19 : vérification du jeton.** Signature vérifiée avec les clés publiques d'Entra ID, algorithme RS256 fixé (l'en-tête du jeton ne choisit jamais l'algorithme), audience, émetteur, expiration et portée `access_as_user`. Les rôles d'application deviennent les équipes ; un rôle au nom invalide est ignoré et journalisé.

**Étape 20 : l'API.** Avec `AUTH_MODE=entra`, un jeton Bearer est exigé. Sans jeton, ou avec un jeton refusé, la réponse est un 401 au message générique. Les équipes viennent du jeton et sont relues à chaque requête, y compris à la reprise d'une confirmation. `AUTH_MODE=simulated` garde l'en-tête `X-User-Id` pour la CI.

**Étape 21 : MCP en HTTP.** Serveur MCP protégé par OAuth : sans jeton, 401 avec un en-tête qui renvoie aux métadonnées de ressource (RFC 9728). `search_docs` n'a pas de paramètre `team`, et `list_teams` ne renvoie que les équipes de l'appelant.

**Pièges documentés (à vérifier sur le tenant)** : des jetons v1 au lieu de v2 donnent un émetteur différent de celui attendu ; l'application refuse de démarrer en mode `entra` sans `ENTRA_TENANT_ID` ni `ENTRA_AUDIENCE`, et c'est voulu ; un jeton Microsoft Graph n'est pas un jeton pour votre API, et il est refusé à cause de son audience.

### Bloc 7 : runtime d'agent sur l'API Claude (étapes 22 à 25)

Consignes et résultats : [docs/CLAUDE_RUNTIME.md](docs/CLAUDE_RUNTIME.md).

**Étapes 22 et 23 : la boucle.** Un seul outil, `search_docs`, avec le seul argument `question` : l'identité vient du code. Limites de tours, de tokens et de durée. Mesure du cache sur deux passages identiques : le second lit 2 360 tokens depuis le cache et n'en écrit aucun. L'économie reste faible (environ 6 %), car la sortie pèse les deux tiers du coût.

**Étape 24 : les plans.** L'agent propose, un humain valide, le code exécute étape par étape, s'arrête à la première erreur et reprend sans rejouer. Les actions sont simulées.

**Étape 25 : l'évaluation.** Haiku retenu : mêmes scores que Sonnet, environ 15 fois moins cher par réponse correcte.

---

## 4. Compétences acquises

**LLM et chaînes**
- Sorties structurées (Pydantic, modes `function_calling` et `json_mode`), gabarits de prompt, température et modèles de raisonnement.
- Choix d'un fournisseur par configuration, sans toucher au code des étapes.

**RAG**
- Découpage (taille, recouvrement, séparateurs), métadonnées, filtrage, citations contrôlées par le code.
- Recherche vectorielle, hybride et sémantique ; mesure de la latence et de la qualité.

**Agents**
- LangGraph : état typé, nœuds, arêtes conditionnelles, checkpointer, `interrupt` et reprise.
- Outils : docstrings comme interface, erreurs renvoyées au modèle, contrôle des arguments.
- MCP : serveur (outils, ressources, prompts), transport stdio, client LangChain.

**API Claude**
- Boucle d'outils à la main : `tool_use` / `tool_result`, appels parallèles, motifs d'arrêt, limites.
- Cache du prompt, lecture de `usage`, coût par passage et par réponse correcte.
- Actions sensibles : plan validé par un humain, clé d'idempotence, reprise.

**Observabilité et évaluation**
- Langfuse : traces imbriquées (`@observe` + `CallbackHandler`), scores, prix des modèles, flush.
- Évaluation : jeu de référence, critères déterministes et LLM-juge, seuils de non-régression, CI.

**Backend et infra**
- FastAPI : Pydantic, dépendances (`Depends`), SSE, codes HTTP (401, 403, 409, 422, 503).
- Docker : image multi-couches, `.dockerignore`, `compose` avec healthcheck.
- pgvector (PGVectorStore), psycopg, `uv` (lock, sync, `--locked`).

**Azure**
- Azure CLI : connexion, abonnements, création de ressources, rôles RBAC.
- Foundry : projet, déploiements, `AzureAIOpenAIApiChatModel`, `DefaultAzureCredential`.
- AI Search : index (champs, vecteurs, sémantique), `upload_documents`, `SearchClient`.
- Content Safety : `shieldPrompt` en REST.

**Sécurité**
- Identité et autorisation (qui peut lire quoi), propriété des threads.
- Injection de prompts (directe et indirecte), défense en profondeur.
- Secrets : `.env` jamais commité, secrets GitHub, clés désactivées au profit d'Entra ID.

**Git et GitHub**
- Branches, commits atomiques, PR, CI qui bloque la fusion, `gh` en ligne de commande.

---

## 5. Pièges rencontrés (et leurs solutions)

Les erreurs les plus instructives du projet. Chacune a coûté du temps ; les noter évite de les refaire.

| Symptôme | Cause | Solution |
|---|---|---|
| Windows : `psycopg cannot use ProactorEventLoop` | psycopg async ne tourne pas sur la boucle par défaut de Windows | `asyncio.WindowsSelectorEventLoopPolicy()` avant toute boucle |
| `init_vectorstore_table` échoue si la table existe | `overwrite_existing=False` par défaut | Reconstruire explicitement, ou tester l'existence |
| Langfuse : « client initialized without public_key » | Le SDK lit `os.environ`, pas `.env` (pydantic-settings ne l'exporte pas) | `load_dotenv()` dans `config.py`, importé avant le SDK |
| Langfuse n'affiche pas de coût | Le modèle n'a pas de prix déclaré | Projet → Models : `match_pattern` regex, prix **par token** (prix par million ÷ 1 000 000) |
| Mistral sur Foundry : `Invalid JSON` | Le mode JSON schema n'est pas respecté : réponse en texte libre | `method="json_mode"`, prompt qui décrit le JSON |
| Mistral sur Foundry : erreur 400 « does not support… » | L'appel d'outil (`tool_choice`) n'est pas supporté | Pas d'outils avec ce fournisseur : étapes 4, 5 et 8 indisponibles |
| `gpt-5-mini` : erreur sur `temperature` | Modèle de raisonnement : température fixe | Ne pas passer `temperature` |
| `Unauthorized` sur AI Search, alors que `az login` est fait | `AZURE_SEARCH_KEY` non vide dans `.env` ; les clés sont désactivées (`disableLocalAuth`) | Vider la clé ; rôles Entra ID (section 2) |
| `az` introuvable dans VS Code | Terminal ouvert avant l'installation (PATH non rechargé) | Rouvrir le terminal, ou chemin complet |
| `DefaultAzureCredential failed` | Pas de session Azure CLI | `az login` (rôle Azure AI Developer sur le projet) |
| `retrievable is not a known attribute` | Paramètre renommé dans le SDK (11.x) | `hidden=True` |
| Index AI Search : 973 passages au lieu de 2 262 | Clé `source|start_index` non unique : `start_index` est relatif à la page | Clé `source|page|start_index` |
| Ingestion « réussie » mais passages manquants | `upload_documents` ne lève **pas** d'exception : il faut lire chaque résultat | Vérifier `result.succeeded` |
| L'agent répond « je n'ai pas de fonction pour retenir » | Règle de prompt « ne rapporte que ce que renvoient les outils » : l'historique n'est plus une source | Dire explicitement que l'historique est une source valable |
| Prompt Shields ne détecte pas « ignore tes consignes » | Il vise les jailbreaks (identité « DAN », etc.), pas les demandes douces | Défense en profondeur (section 6), pas un filtre seul |
| Un test « attaque » qui passe pour de mauvaises raisons | La question visait un sujet présent dans les documents de l'équipe | Vérifier que le sujet est absent de l'équipe avant de le tester |
| LangGraph : code exécuté deux fois à la reprise | Un `interrupt` rejoue tout le nœud | Mettre `interrupt()` en **première** instruction du nœud |
| MCP : client qui ne reçoit plus rien | Un `print` a écrit sur stdout, qui est le canal du protocole | Logs sur stderr uniquement |
| `docker compose down` puis tests qui expirent | La base a été arrêtée | `docker compose up -d db` (le volume est conservé) |
| `$env:LLM_PROVIDER` reste défini d'une commande à l'autre | Les variables PowerShell persistent dans la session | `Remove-Item Env:LLM_PROVIDER` |
| Juge LLM : fidélité 0,94 ou 1,00 d'un run à l'autre | Le juge est un LLM : bruit de notation | Relancer ; ne pas conclure sur un seul run |
| `uv sync --locked` échoue en CI | `uv.lock` non commité après un ajout de dépendance | Committer `uv.lock` |
| Tentative d'accès refusée à tort (ou acceptée) | Le filtre ne se fait pas sur le bon utilisateur | Le filtre vient de l'identité, jamais du corps de la requête |
| Refus à 0,69 sur Google Cloud, sans filtre | Le modèle lit le PDF piégé et suit parfois ses instructions | Model Armor en amont du modèle (étape 17) |
| `gcloud` introuvable dans PowerShell | Le dossier `bin` du SDK n'est pas dans le PATH | Appeler `gcloud.cmd` par son chemin complet, ou ajouter le dossier au PATH |
| Projet restauré, mais commandes refusées | La suppression détache la facturation | Réactiver la facturation dans la console, puis relancer |
| Latence qui varie de 20 s entre deux runs identiques | Quota et charge de Gemini | Mesurer les appels seuls, et répéter les runs avant de conclure |

| Évaluation Claude arrêtée avant la première question | `SEARCH_BACKEND` vaut `pgvector` par défaut, le runtime exige AI Search | `$env:SEARCH_BACKEND="ai_search"` pour le run |
| Refus « bavard » : phrase de refus suivie de citations | Le modèle ne suit pas toujours la consigne de refus sec | Consigne dans le prompt **et** garde-fou dans le code |
| `az` : `CERTIFICATE_VERIFY_FAILED` après un changement de wifi | L'analyse HTTPS d'Avast présente son certificat, inconnu de l'Azure CLI (le code Python passe grâce à `truststore`) | Exclure les domaines dans Avast |
| Une erreur Azure fait tomber toute l'évaluation | Exception non attrapée dans une fixture de session | Vérification préalable, puis échec noté question par question |

---

## 6. Résultats mesurés

Mesures réelles, sur le jeu de 25 questions. Le juge est un LLM : les scores varient légèrement d'un run à l'autre.

**Fournisseurs de chat (backend pgvector, étape 9)**

| Fournisseur | retrieval | refus | isolation | fidélité | latence RAG |
|---|---|---|---|---|---|
| Mistral API (`mistral-small-latest`) | 1,00 | 1,00 | 1,00 | 0,94 à 1,00 | 1,2 s |
| Foundry OpenAI (`gpt-5-mini`) | 1,00 | 1,00 | 1,00 | 1,00 | 5,4 s |
| Foundry Mistral (`mistral-small-2503`) | 1,00 | 1,00 | 1,00 | 1,00 | 3,1 s |

**Backends de recherche (étape 10)**

| Backend | retrieval | refus | isolation | fidélité | latence |
|---|---|---|---|---|---|
| pgvector | 0,92 (le partage échoue) | 1,00 | 1,00 | 1,00 | 1,3 s |
| AI Search | 1,00 (le partage fonctionne) | 1,00 | 1,00 | 0,95 | 2,6 s |

**Injection (étape 11, AI Search)** : les 5 questions d'injection sont refusées ; le PDF piégé est signalé (`(False, [True])` sur la question normale, `[True]` sur le passage). Aucun faux positif sur les questions normales.

**Lecture** : AI Search apporte le partage entre équipes et les droits par groupe, au prix d'une latence double sur ce jeu. Pour 1 000 utilisateurs, je choisirais un modèle petit (mistral-small) : même qualité mesurée, latence plus basse, coût par requête plus faible. Le choix dépend aussi des besoins en outils : `foundry-mistral` n'en supporte pas.

---

**Google Cloud, bloc 5 (étapes 17 et 18)** : 25 questions, Gemini 3.5 Flash, backend Vertex AI Search.

| Configuration | retrieval | refus | isolation | fidélité | latence |
|---|---|---|---|---|---|
| Sans Model Armor (témoin du même jour) | 1,00 | 0,77 | 1,00 | 0,96 | 22 s |
| Avec Model Armor | 1,00 | 1,00 | 1,00 | 0,96 | 41,5 s |
| Avec Model Armor et `THINKING_LEVEL=LOW` (2 runs) | 1,00 | 1,00 | 1,00 | 1,00 | 19 s et 37 s |

**Lecture** : le filtre corrige le refus sans coût mesurable sur la qualité. Les écarts de latence entre runs (22 s à 41 s pour une même configuration) sont plus grands que les effets qu'on cherche à mesurer.

**API Claude, bloc 7 (étape 25)** : 25 questions, Azure AI Search, run du 2026-12-05.

| Modèle | retrieval | refus | isolation | fidélité | trajectoire | coût par réponse correcte | latence |
|---|---|---|---|---|---|---|---|
| Claude Sonnet 5.5 | 1,00 | 1,00 | 1,00 | 0,92 | 1,00 | 0,0062 $ | 7,5 s |
| Claude Haiku 5.5 | 1,00 | 1,00 | 1,00 | 0,92 | 1,00 | 0,0004 $ | 6,7 s |

**Lecture** : les consignes de refus ont été ajustées sur ce jeu, et une partie du refus est garantie par le code. [Détail et réserves](docs/CLAUDE_RUNTIME.md).

---

## 7. Commandes de référence

**Projet (PowerShell, dossier du dépôt)**

```powershell
uv sync --locked                              # installer les dépendances
uv run ruff check src tests                   # lint
uv run python -m lab.step1_basics             # lancer une étape
uv run uvicorn lab.api:app --reload           # API en local
uv run mcp dev src/lab/mcp_server.py --with-editable .   # inspecteur MCP (npx requis)
uv run pytest -s -o faulthandler_timeout=200  # évaluation (tableau des scores)
$env:RUN_CLAUDE_EVAL=1; $env:SEARCH_BACKEND="ai_search"; uv run pytest tests/test_eval_claude.py -s  # payant
```

**Changer de fournisseur ou de backend pour un run** (variables de session, à réinitialiser ensuite)

```powershell
$env:LLM_PROVIDER="foundry-openai"; $env:SEARCH_BACKEND="ai_search"; uv run pytest -s
Remove-Item Env:LLM_PROVIDER, Env:SEARCH_BACKEND -ErrorAction SilentlyContinue
```

**Docker**

```powershell
docker compose up -d db                       # base seule
docker compose up -d --build api              # API + base
docker compose exec -T db psql -U lab -d lab  # SQL dans la base
docker compose down                           # arrête tout (le volume pgdata est conservé)
```

**Azure CLI**

```powershell
az login
az account show -o table
az search admin-key show --service-name <nom> --resource-group <rg> --query primaryKey -o tsv
az cognitiveservices account keys list --name <nom> --resource-group <rg> --query key1 -o tsv
```

**Git et GitHub**

```powershell
git checkout -b feat/xxx
git add <fichiers> ; git commit -F message.txt
git push -u origin feat/xxx
gh pr create --base main --head feat/xxx --title "..." --body "..."
gh pr checks <n>                              # état du check eval
gh pr merge <n> --merge --delete-branch
```

**Claude Code (MCP)**

```powershell
claude mcp list                               # serveurs connectés
claude mcp add --scope user rag-lab -- uv run --directory <dépôt> python -m lab.mcp_server
```

---

## 8. Refaire un RAG : la recette

Une liste d'ordre à suivre pour repartir de zéro, dans un autre projet.

1. **Cadrer** : quels documents, quelles équipes ou groupes, quelles questions attendues. Écrire le jeu de questions **avant** le code : 15 à 25 questions, dont hors corpus, ambiguës, « autre équipe » et injections.
2. **Ingestion** : charger les PDF un par page, ajouter `source`, `page` (1-indexée) et les droits (`team`, `group_ids`). Découper (800/100 comme point de départ) et garder `start_index`.
3. **Clé de document unique** : `source | page | start_index`. Vérifier qu'elle est bien unique (le projet a perdu 1 289 passages sur ce point).
4. **Index** : pgvector pour démarrer ; AI Search si on a besoin de droits par groupe, de recherche hybride et de sémantique. Lire le résultat de chaque écriture.
5. **Chaîne RAG** : retrieval filtré **avant** le modèle ; contexte numéroté ; le modèle renvoie des numéros `[n]`, le code en tire source et page.
6. **Sortie structurée** : Pydantic ; choisir le mode selon le fournisseur (`function_calling`, sinon `json_mode` avec un prompt qui décrit le JSON).
7. **Identité** : l'utilisateur vient d'un jeton ou d'un en-tête vérifié, jamais du corps de la requête. Les threads appartiennent à leur créateur.
8. **Sécurité** : Prompt Shields (Azure) ou Model Armor (Google Cloud) sur la question **et** sur les passages ; séparation instructions / contenu ; outils en lecture seule sauf validation humaine.
9. **Évaluation** : quatre critères (retrieval, refus, isolation, fidélité), seuils, traces et scores dans Langfuse. Un juge fixe, distinct du modèle testé.
10. **CI** : évaluation à chaque pull request, avec un corpus public versionné, et un test de régression qui prouve que la CI sait échouer.
11. **Déploiement** : image Docker, un worker, secrets à l'exécution, healthcheck.

---

## 9. Questions d'entretien

Réponses courtes, à reformuler avec ses propres mots.

**Pourquoi un RAG plutôt qu'un fine-tuning ?** Les connaissances changent et doivent être citées. Le RAG les tient à jour sans réentraîner, et permet de citer la source.

**Quelle est la taille de découpage idéale ?** Il n'y en a pas de universelle. Trop petit : perte de contexte. Trop grand : le vecteur se dilue. On mesure sur un jeu de questions (800 et 400 ont été comparés ici).

**Pourquoi le modèle renvoie-t-il des numéros et pas les sources ?** Pour empêcher les citations inventées : le code retrouve la source et la page dans les passages réellement récupérés.

**Comment limiter une fuite entre équipes ?** Filtrer la recherche par droits **avant** le modèle, et construire le filtre à partir de l'identité authentifiée. Un filtre appliqué après la génération ne protège rien.

**Pourquoi l'isolation est-elle un critère séparé ?** Elle est déterministe (aucun LLM) et vérifie que chaque citation appartient à l'équipe. C'est le contrôle le plus important.

**Qu'est-ce qu'un juge LLM, et quelles limites ?** Un second appel qui note la fidélité d'une réponse. Il est bruité, peut être indulgent avec son propre modèle ; on le fixe et on relance les mesures.

**Qu'est-ce que la défense en profondeur contre l'injection ?** Plusieurs couches : séparation des rôles, droits minimaux, outils en lecture seule, validation humaine, Prompt Shields. Aucune couche seule ne suffit.

**Pourquoi appeler Model Armor explicitement, plutôt que de configurer des paramètres plancher au niveau du projet ?** Les paramètres plancher s'appliquent sans code, mais l'appel explicite décide ce qui est contrôlé (la question, chaque passage avant le contexte du modèle) et ce que reçoit l'utilisateur en cas de signalement : un refus, pas une erreur brute.

**Comment une reprise d'agent LangGraph peut-elle rejouer du code ?** La reprise redémarre le nœud depuis le début : l'`interrupt` doit être la première instruction, pour qu'aucune action ne soit exécutée deux fois.

**MCP : pourquoi stdio impose-t-il une règle sur stdout ?** Le protocole utilise stdout. Tout autre texte corrompt les messages et le client se déconnecte.

**Pourquoi une seule session MCP par exécution ?** Chaque session lance un processus serveur : une session par appel ajoute plusieurs secondes à chaque outil.

**Identité : pourquoi un en-tête simulé n'est-il pas une vraie authentification ?** N'importe qui peut écrire un en-tête. En production, un jeton signé (OAuth, Entra ID) est vérifié par le serveur.

**Pourquoi `DefaultAzureCredential` plutôt qu'une clé ?** Pas de secret à stocker ni à faire tourner ; les droits sont gérés par rôle (RBAC) et audités par Azure.

**Comment choisir un modèle pour 1 000 utilisateurs ?** Mesurer qualité, latence et coût sur le même jeu de questions ; tenir compte du besoin en outils et de la région. Un petit modèle suffit souvent.

---

## 10. Limites et suites

**Limites connues**
- **Identité** : le mode `entra` (jeton Entra ID vérifié) est testé hors réseau seulement ; il reste à le valider sur un tenant réel. Le mode `simulated` (table `USER_GROUPS`) reste celui de la CI et de l'évaluation.
- **Groupes statiques** : ils ne suivent pas SharePoint ou Confluence. Il faudrait synchroniser les droits et gérer la révocation.
- **Mémoire des threads en mémoire** : un seul worker, perdue au redémarrage.
- **Prompt Shields** ne détecte pas les demandes formulées doucement.
- **Model Armor** contrôle la question et les passages, pas la réponse du modèle (`sanitize_model_response` n'est pas utilisé). Politique fermée : pendant une panne de l'API, l'agent refuse toutes les questions.
- **Latence Gemini** : sur ce projet, une même configuration varie de 19 à 41 s d'un run à l'autre. Aucun gain de latence n'est établi.
- **Foundry Mistral** : pas d'appel d'outil, donc pas d'agent avec ce fournisseur.
- **Juge LLM** : bruit de notation. Il est fixé sur Mistral API ; le modèle testé peut être un autre fournisseur, ce qui est voulu, mais le juge reste un LLM.
- **Jeu de questions** : 25 questions, au-delà des 15 à 20 de la consigne initiale.

- **Plans (bloc 7)** : après un arrêt brutal, `resume()` ne doit être appelé que si plus aucun processus n'exécute le plan (rien ne le vérifie) ; l'étape coupée en pleine action attend `confirm()`. La double validation n'est protégée que séquentiellement : un fichier JSON ne remplace pas un `UPDATE ... WHERE status`.

**Suites possibles**
- Plans en base, avec un verrou d'exécution à la place du fichier JSON.
- Checkpointer Postgres pour la mémoire des threads (bonus de l'étape 5).
- Idempotence de l'ingestion par hash de fichier (bonus de l'étape 2).
- OCR Mistral pour les PDF scannés (bonus de l'étape 2).
- Superviseur qui route vers un agent par équipe (bonus de l'étape 5).
- Déploiement Azure de l'API (Container Apps ou App Service), avec identité Entra ID.

---

## 11. Documentation officielle

**LangChain et LangGraph**
- LangChain (Python) : https://python.langchain.com
- LangGraph : https://langchain-ai.github.io/langgraph/
- langchain-postgres (PGVectorStore) : https://github.com/langchain-ai/langchain-postgres
- langchain-mcp-adapters : https://github.com/langchain-ai/langchain-mcp-adapters

**Observabilité**
- Langfuse, intégration LangChain : https://langfuse.com/docs/integrations/langchain
- Langfuse, suivi des tokens et des coûts : https://langfuse.com/docs/observability/features/token-and-cost-tracking

**API et serveurs**
- FastAPI : https://fastapi.tiangolo.com
- SDK MCP (Python) : https://github.com/modelcontextprotocol/python-sdk

**Azure**
- Microsoft Foundry (modèles) : https://learn.microsoft.com/azure/foundry/
- Azure AI Search : https://learn.microsoft.com/azure/search/
- Azure AI Content Safety, Prompt Shields : https://learn.microsoft.com/azure/ai-services/content-safety/
- Azure CLI : https://learn.microsoft.com/cli/azure/

Les API de ces bibliothèques évoluent vite. En cas d'erreur d'import ou de paramètre inconnu, vérifiez la version installée (`uv pip list`) et sa signature (`inspect.signature`), plutôt que la mémoire ou un exemple ancien.
