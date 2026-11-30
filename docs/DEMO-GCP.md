# Démo : agent RAG multi-équipes sur Google Cloud (ADK, Gemini, Vertex AI Search, Agent Engine)

Démo de 5 à 7 minutes. Objectif : montrer un agent qui répond à partir de documents auxquels l'utilisateur a accès, qui garde le fil d'une conversation, et qui est déployé et tracé sur Google Cloud.

## Avant la démo

- Le projet Google Cloud et l'instance Agent Engine existent encore (sinon, voir la fin du document).
- Un terminal ouvert à la racine du dépôt, `uv` installé.
- Les captures de référence sont dans `docs/images/`, au cas où le réseau fait défaut le jour J.

## Parcours

### 1. Présenter l'architecture (1 min)

Un agent ADK (`LlmAgent`) avec deux outils : une recherche dans Vertex AI Search, filtrée par l'identité de l'utilisateur, et `list_teams`, fourni par un serveur MCP. Le modèle est Gemini ; les documents sont dans un data store indexé à partir d'un bucket Cloud Storage.

Point à dire : **le modèle ne choisit jamais l'équipe**. C'est l'identité, transmise par l'application, qui détermine ce qui est accessible.

### 2. Montrer la mémoire de session (1 min)

Lancer l'interface de test :

```
uv run adk web agents
```

Ouvrir `http://127.0.0.1:8000/dev-ui/?app=rag_agent`, puis dans le chat :

1. « Retiens que mon projet s'appelle Alpha. »
2. « Comment s'appelle mon projet ? » → l'agent répond « Alpha ».

Ce qu'on démontre : la conversation est gardée par une session ADK, sans code de mémoire dans l'application.

### 3. Montrer une trace (2 min)

Capture de référence : `docs/images/gcp-agent-trace.png`.

Dans l'onglet **Traces** d'`adk web`, ou dans la console Vertex AI (Agent Engine > agent > observabilité), ouvrir une invocation. On voit :
- trois appels à Gemini, de 2,3 s, 3,7 s et 1,8 s ;
- l'appel à `search_docs`, qui ne dure que quelques millisecondes côté outil ;
- la latence totale : environ 18 s, dont une partie de démarrage à froid.

Ce qu'on démontre : chaque étape (modèle, outil, arguments, résultat) est observable, et la latence se décompose.

### 4. Montrer la sécurité par identité (1 min)

Dans un terminal, la même question posée avec deux identités :

```
uv run python -c "from types import SimpleNamespace as N; from agents.rag_agent.search import search_docs as s; q='cherche dans le rapport du Sénat sur l IA'; print('ALICE', sorted({p['source'] for p in s(q, N(user_id='alice')).get('passages', [])})); print('BOB', sorted({p['source'] for p in s(q, N(user_id='bob')).get('passages', [])}))"
```

Résultat attendu :
- **alice** (groupe `juridique`) ne reçoit aucun document `numerique/` ;
- **bob** (groupe `numerique`) reçoit le rapport du Sénat.

Ce qu'on démontre : le filtre `group_ids` est construit à partir de l'identité, côté serveur. Un client ne peut pas demander une autre équipe.

### 5. Montrer l'appel déployé (1 min)

```
uv run python scripts/call_agent_engine.py
```

Le script ouvre une session sur l'agent déployé sur Agent Engine, pour `alice`, et pose trois questions : la mémoire, puis une question sur les mots de passe, dont la réponse ne cite que des documents `juridique/`.

Ce qu'on démontre : le même agent tourne en production, appelé par un client qui transmet l'identité de l'utilisateur.

### 6. Parler des résultats (1 min)

Le tableau comparatif est dans `docs/GCP.md`. En résumé :
- retrieval et isolation : identiques sur Azure et sur GCP ;
- refus : Azure 1,00, GCP 0,69. Sur GCP, il n'y a pas d'équivalent de Prompt Shields : le modèle lit un document piégé.
- latence : Azure environ 2,6 s, GCP environ 18 à 30 s avec un modèle « thinking ».

## Questions probables, et réponses courtes

**Pourquoi avoir fait le même projet sur Azure et sur GCP ?** Pour comparer les plateformes sur le même jeu d'évaluation, avec les mêmes critères et les mêmes seuils. Ce qui change : le framework d'agent, le modèle, la recherche et l'hébergement.

**Qui authentifie l'utilisateur final ?** Une application devant l'agent, par exemple via un SSO. Elle transmet l'identité, et l'agent n'est jamais exposé directement au navigateur. C'est pour cela que `user_id` n'est jamais rempli par le modèle.

**Pourquoi le refus est-il moins bon sur GCP ?** Azure a Prompt Shields, qui analyse la question et les passages avant le modèle. Sur GCP, il faudrait un équivalent (par exemple Model Armor). Sans lui, les seules défenses sont la séparation des rôles dans le prompt et les droits minimaux.

**Que mesure `adk eval` que notre test ne mesure pas ?** La trajectoire : le bon outil, appelé avec les bons arguments. Notre test ne regarde que la réponse et les passages cités.

**Combien coûte un déploiement ?** Sur le mois de démo : 0,01 € de Gemini, les autres services n'ont pas encore été facturés au volume de test. Le coût se calcule par appel de modèle et par requête de recherche.

## Après la démo

Si le projet est supprimé, les captures et ce document restent dans le dépôt. Pour reproduire la démo, il faudra recréer le projet, le bucket, le data store et l'instance Agent Engine, en suivant `docs/GCP.md`.
