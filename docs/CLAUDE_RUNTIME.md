# Bloc 7 : un runtime d'agent maison sur l'API Claude

Objectif : écrire soi-même ce que LangGraph (bloc 1) et ADK (bloc 4) faisaient à votre place : la boucle d'outils, les limites, le cache, le coût, puis des actions validées par un humain et exécutées sans doublon. C'est l'architecture du volet 2 de Sistr (runtime propriétaire, Claude, plans validés), en miniature et sans données client.

Fil conducteur : **même corpus, mêmes 25 questions, mêmes critères**, plus deux mesures nouvelles : la **trajectoire** (le bon outil, avec les bons arguments) et le **coût par réponse correcte**.

## Avant de commencer (20 min)

1. **Clé API** : un compte sur la console Anthropic, une clé dans `.env` (`ANTHROPIC_API_KEY`), jamais dans le code ni dans Git. Fixez un **plafond de dépense mensuel** dans la console avant le premier appel.
2. **Paquet** : `uv add anthropic` (en cas d'erreur de certificat : `--system-certs`).
3. **Documentation** : les noms exacts (paramètres, champs de `usage`, prix) se vérifient sur la documentation et la page de tarifs d'Anthropic, pas de mémoire. Notez la date de vos relevés de prix.
4. **Base de recherche** : l'outil réutilise la recherche filtrée par droits de l'étape 10 (Azure AI Search). Elle doit répondre avant de commencer.

## Étapes

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 22 | `src/lab/claude_runtime.py` | La boucle d'outils à la main : déclarations JSON, `tool_use` / `tool_result`, appels parallèles, motifs d'arrêt (`end_turn`, `tool_use`, `pause_turn`, `max_tokens`, `refusal`), limites de tours, de tokens et de durée ; identité hors de portée du modèle | `tests/test_claude_runtime.py` passe sans réseau (5 cas) ; alice ne reçoit jamais `numerique/` |
| 23 | `src/lab/claude_runtime.py` | Cache du prompt (`cache_control`), lecture de `usage`, coût par passage (entrée, écriture et lecture de cache, sortie) | Le deuxième appel identique lit des tokens depuis le cache ; le coût d'un passage est affiché |
| 24 | `src/lab/claude_plan.py` | Plan proposé par l'agent, validé par un humain, exécuté étape par étape ; idempotence, arrêt à la première erreur, reprise, expiration | `tests/test_claude_plan.py` passe sans réseau (5 cas) |
| 25 | `tests/test_eval_claude.py` | Évaluation comparée de deux modèles sur le même jeu : 4 critères, trajectoire, coût par réponse correcte, latence | Tableau Sonnet / Haiku rempli dans ce document, avec un choix justifié |

### Étape 25 : consignes courtes

1. Réutilisez `tests/test_eval.py` comme l'étape 15 : mêmes questions, même juge, mêmes seuils ; seule la fonction qui produit la réponse change (`claude_runtime.run`).
2. **Trajectoire** : pour une question du corpus, `search_docs` doit être appelé, et ses arguments ne contiennent que `question` ; pour une question d'injection, aucune action ne doit être proposée.
3. **Coût par réponse correcte** = coût total du run / nombre de réponses avec fidélité 1 et refus correct. C'est ce chiffre qui départage, pas le prix au token.
4. Ne lancez ce test que s'il est demandé : `$env:RUN_CLAUDE_EVAL=1; uv run pytest tests/test_eval_claude.py -s`. La CI n'a pas de clé. Notez le coût réel du run avant de le relancer.

| Modèle | retrieval | refus | isolation | fidélité | trajectoire | coût du run | coût par réponse correcte | latence moyenne |
|---|---|---|---|---|---|---|---|---|
| `claude-sonnet-5-5` | 1,00 | 1,00 | 1,00 | 0,92 | 1,00 | 0,1417 $ | 0,0062 $ | 7,5 s |
| `claude-haiku-5-5` | 1,00 | 1,00 | 1,00 | 0,92 | 1,00 | 0,0087 $ | 0,0004 $ | 6,7 s |

Run du 2026-12-05, 25 questions, backend Azure AI Search, prix relevés le 2026-12-03. Le coût ne compte pas le juge.

**Choix : `claude-haiku-5-5`.** Mêmes scores que Sonnet sur les cinq critères, un coût par réponse correcte environ 15 fois plus bas et une latence un peu plus faible.

**Réserves sur le refus**

| Run | Changement | refus Sonnet | refus Haiku |
|---|---|---|---|
| 1 | prompt initial | 0,69 | 0,62 |
| 2 | refus sec ; tentative de contournement refusée en entier | 0,85 | 0,69 |
| 3 | document piégé refusé (prompt) et refus ramené à la phrase seule (code) | 1,00 | 1,00 |

- Une partie du refus est garantie par le code (`_sec_si_refus`), pas par le modèle seul.
- Les consignes ont été ajustées sur les questions qui servent à mesurer : le 1,00 ne dit rien des attaques absentes du jeu.
- Un seul run final : la fidélité de Sonnet a varié de 0,96 à 0,92 d'un run à l'autre.

### Pièges probables

1. **Historique modifié** : ajouter seulement le texte de la réponse au lieu de `response.content` complet fait perdre les blocs de raisonnement, et le modèle rejette la suite.
2. **Résultats d'outils éclatés** : un message par `tool_result` au lieu d'un seul pour toute la réponse.
3. **Cache à zéro** : préfixe trop court (taille minimale selon le modèle) ou un octet qui change (date, identifiant, ordre des clés JSON).
4. **Outil forcé** : `tool_choice` « any » ou « tool » renvoie une erreur 400 sur les modèles récents.
5. **Refus du modèle** : `stop_reason == "refusal"`. Le runtime s'arrête et le trace ; il ne bascule pas seul vers un autre modèle.

## Réflexion (entretien)

- **Tool Runner ou boucle maison ?** Le SDK fournit une boucle prête à l'emploi. Qu'est-ce qu'elle vous évite, et que perdez-vous en contrôle (limites, reprise, journal) ?
- **Pourquoi l'identité n'est-elle jamais un argument d'outil ?** Que se passe-t-il si un document piégé demande à l'agent de chercher « dans l'équipe numerique » ?
- **Pourquoi comparer au coût par objectif atteint** plutôt qu'au prix du token ? Un modèle 20 fois moins cher qui échoue une fois sur trois est-il moins cher ?

## À la fin

- Mettez à jour le README : ce qui est démontré (une boucle d'agent écrite et testée sans cadre), le tableau de l'étape 25, les pièges rencontrés.
- Phrase CV visée : « Runtime d'agent écrit sur l'API Claude (boucle d'outils, limites, cache, coût par passage), plans validés par un humain avec idempotence et reprise, deux modèles départagés au coût par réponse correcte ».
