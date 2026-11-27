"""Étape 9 : modèles Azure AI Foundry, et bascule de fournisseur par configuration.

Objectif : le même agent, sans changer son code, sur Mistral API ou sur Foundry.

Consignes :
1. Dans le portail Foundry : créez un projet, déployez 2 modèles de chat
   (un modèle OpenAI et un modèle Mistral du catalogue) et un modèle d'embeddings.
   Notez le « project endpoint » (https://<ressource>.services.ai.azure.com/api/projects/<projet>).
2. Paquet langchain-azure-ai : `from langchain_azure_ai.chat_models import AzureAIOpenAIApiChatModel`,
   avec project_endpoint, credential=DefaultAzureCredential() (rôle « Azure AI Developer » requis)
   et model=<nom du déploiement>. Avec une clé : paramètre `endpoint` au lieu de `project_endpoint`.
3. Ajoutez dans config.py un champ LLM_PROVIDER (« mistral » | « foundry ») et une fonction
   get_chat_model() utilisée PARTOUT (étapes 1 à 8 et le juge de l'évaluation).
   Gardez le juge sur un modèle fixe : sinon vous comparez des notes données par des juges différents.
4. Lancez `uv run pytest -s` pour chaque modèle. Relevez : scores, latence moyenne, coût
   (Langfuse calcule le coût si le modèle y est déclaré, sinon notez les tokens).

Terminé quand : un tableau de 3 lignes (Mistral API, Foundry OpenAI, Foundry Mistral)
× colonnes (retrieval, refus, isolation, fidélité, latence, coût / 100 questions).
Réflexion (entretiens) : quel modèle choisiriez-vous pour 1 000 utilisateurs, et pourquoi ?
"""


def get_chat_model():
    """Retourne le modèle de chat selon settings.llm_provider."""
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
