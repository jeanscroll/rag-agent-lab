# Bloc 3 : Azure (AI Foundry, AI Search, Content Safety)

Objectif : faire tourner le même agent sur la pile Microsoft que les grands comptes français utilisent, et combler deux gaps du CV : les droits d'accès dans la recherche (« security trimming ») et la protection contre l'injection de prompts.

## Avant de commencer (30 min)

1. Compte Azure (crédit d'essai si nouveau compte) et Azure CLI : `az login`.
2. **Alerte budget** sur l'abonnement (Cost Management > Budgets), par exemple 30 € avec alerte à 50 % et 90 %. À faire AVANT de créer quoi que ce soit.
3. Un seul groupe de ressources pour tout le bloc (ex. `rg-rag-lab`) : à la fin, on supprime le groupe et tout disparaît.
4. Région : choisissez-en une où les modèles visés sont disponibles dans Foundry (vérifiez dans le catalogue avant de créer le projet).
5. Authentification : préférez `DefaultAzureCredential` (votre `az login`) aux clés. Si vous utilisez des clés, elles vont dans `.env`, jamais dans git.

## Étapes

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 9 | `src/lab/step9_foundry.py` | Projet Foundry, déploiement de 2 modèles (un OpenAI, un Mistral), bascule de fournisseur par configuration | Le même jeu d'évaluation tourne sur Mistral API et sur 2 modèles Foundry ; tableau qualité / coût / latence |
| 10 | `src/lab/step10_ai_search.py` | Index Azure AI Search, recherche hybride + reranking sémantique, filtre de sécurité par groupes (`group_ids`) | Un utilisateur du groupe A ne récupère jamais un document du groupe B, même en demandant explicitement ; comparaison pgvector vs AI Search sur vos scores |
| 11 | `src/lab/step11_content_safety.py` | Prompt Shields sur la question ET sur les passages récupérés (injection indirecte) | Un document piégé est détecté et écarté ; nouvelle catégorie « injection » dans l'évaluation |

## À la fin

- Supprimez le groupe de ressources (`az group delete -n rg-rag-lab`) si vous n'en avez plus besoin, ou baissez les niveaux de service.
- Ajoutez au README principal : schéma d'architecture, tableau comparatif des modèles, scores avant / après Prompt Shields.
- Phrase CV visée : « Agent RAG multi-équipes (LangGraph, MCP, Langfuse), déployé sur Azure AI Foundry et AI Search, avec filtrage par droits d'accès, détection d'injection de prompts et évaluation automatisée en CI ».
