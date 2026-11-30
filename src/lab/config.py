"""Configuration centralisée, lue depuis .env.

Les autres modules importent `settings` et ne lisent jamais os.environ directement.

Le .env est cherché à la racine du projet (et non dans le répertoire courant), pour
que `uv run` fonctionne depuis n'importe quel sous-dossier.

Choix du modèle de chat : LLM_PROVIDER = mistral | foundry-openai | foundry-mistral.
get_chat_model() est utilisée partout ; get_judge_model() reste fixe (juge de l'évaluation).
"""

from pathlib import Path
from typing import Literal

from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from langchain_azure_ai.chat_models import AzureAIOpenAIApiChatModel
from langchain_mistralai import ChatMistralAI
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

# Le SDK Langfuse lit os.environ (et non pydantic-settings) : on exporte le .env vers l'environnement.
# load_dotenv ne remplace pas une variable déjà définie dans le shell.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Obligatoire : sans clé, l'import échoue tout de suite avec un message clair.
    # Gardée même avec Foundry : les embeddings restent sur mistral-embed.
    mistral_api_key: str = Field(..., min_length=1)
    chat_model: str = "mistral-small-latest"
    embedding_model: str = "mistral-embed"
    embedding_size: int = 1024
    database_url: str = "postgresql+psycopg://lab:lab@localhost:6024/lab"
    vector_table: str = "documents"

    # Fournisseur du modèle de chat (étapes 1 à 8). Le juge de l'évaluation n'en dépend pas.
    llm_provider: Literal["mistral", "foundry-openai", "foundry-mistral"] = "mistral"
    # Foundry : authentification par `az login` (rôle « Azure AI Developer »), sans clé.
    azure_ai_project_endpoint: str = ""
    azure_chat_deployment: str = "gpt-5-mini"            # déploiement OpenAI (provider foundry-openai)
    azure_mistral_deployment: str = "mistral-small-2503"  # déploiement Mistral (provider foundry-mistral)

    # Azure AI Content Safety (étape 11) : Prompt Shields, endpoint et clé lus depuis .env.
    content_safety_endpoint: str = ""
    content_safety_key: str = ""

    # Backend de recherche pour l'évaluation : pgvector (étapes 2-3) ou AI Search (étape 10).
    search_backend: Literal["pgvector", "ai_search"] = "pgvector"

    # Azure AI Search (étape 10) : clé d'administration, lue depuis .env.
    azure_search_endpoint: str = ""
    azure_search_key: str = ""
    azure_search_index: str = "rag-lab"

    # Bloc 4 : Google Cloud (étape 13, ingestion). L'agent ADK (agents/rag_agent) lit ses
    # propres variables : il ne dépend pas de ce paquet.
    google_cloud_project: str = ""
    gcs_bucket: str = ""
    vertex_search_location: str = "eu"
    vertex_search_datastore: str = ""

    # Bloc 6 : identité Entra ID (étapes 19 à 21). Rien de secret : on vérifie des jetons.
    auth_mode: Literal["simulated", "entra"] = "simulated"  # simulated = X-User-Id (CI, évaluation)
    entra_tenant_id: str = ""
    entra_audience: str = ""  # jetons v2 : l'identifiant client (GUID) de l'API
    entra_scope: str = "access_as_user"
    # Serveur MCP en HTTP (étape 21) : écoute locale par défaut.
    mcp_http_host: str = "127.0.0.1"
    mcp_http_port: int = 8001

    @model_validator(mode="after")
    def _entra_requires_tenant_and_audience(self):
        # Refus de démarrer plutôt que de vérifier des jetons contre un émetteur ou une audience vides.
        if self.auth_mode == "entra" and not (self.entra_tenant_id and self.entra_audience):
            raise ValueError("AUTH_MODE=entra exige ENTRA_TENANT_ID et ENTRA_AUDIENCE dans .env")
        return self

    # Langfuse : lus aussi par le SDK via os.environ ; déclarés ici pour la validation et la doc.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"


settings = Settings()


def get_chat_model(temperature: float = 0.0):
    """Modèle de chat du fournisseur choisi (settings.llm_provider)."""
    if settings.llm_provider == "mistral":
        return ChatMistralAI(
            model=settings.chat_model,
            api_key=settings.mistral_api_key,
            temperature=temperature,
        )
    foundry_kwargs = {
        "project_endpoint": settings.azure_ai_project_endpoint,
        "credential": DefaultAzureCredential(),
    }
    if settings.llm_provider == "foundry-openai":
        # gpt-5-mini est un modèle de raisonnement : il n'accepte pas de température.
        return AzureAIOpenAIApiChatModel(model=settings.azure_chat_deployment, **foundry_kwargs)
    return AzureAIOpenAIApiChatModel(
        model=settings.azure_mistral_deployment,
        temperature=temperature,
        **foundry_kwargs,
    )


def structured_chat_model(schema):
    """Modèle de chat qui renvoie un objet `schema`.

    Mistral sur Foundry n'accepte ni le mode JSON schema, ni l'appel d'outil (erreur 400) :
    on utilise le mode JSON. Les autres fournisseurs gardent l'appel d'outil.
    Les prompts doivent alors demander explicitement un JSON avec les bonnes clés.
    """
    method = "json_mode" if settings.llm_provider == "foundry-mistral" else "function_calling"
    return get_chat_model().with_structured_output(schema, method=method)


def get_judge_model():
    """Juge de l'évaluation : toujours le même modèle, quel que soit le fournisseur testé."""
    return ChatMistralAI(
        model=settings.chat_model,
        api_key=settings.mistral_api_key,
        temperature=0,
    )
