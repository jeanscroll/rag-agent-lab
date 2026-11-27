"""Configuration centralisée, lue depuis .env.

Les autres modules importent `settings` et ne lisent jamais os.environ directement.

Le .env est cherché à la racine du projet (et non dans le répertoire courant), pour
que `uv run` fonctionne depuis n'importe quel sous-dossier.
"""

from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

# Le SDK Langfuse lit os.environ (et non pydantic-settings) : on exporte le .env vers l'environnement.
# load_dotenv ne remplace pas une variable déjà définie dans le shell.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Obligatoire : sans clé, l'import échoue tout de suite avec un message clair.
    mistral_api_key: str = Field(..., min_length=1)
    chat_model: str = "mistral-small-latest"
    embedding_model: str = "mistral-embed"
    embedding_size: int = 1024
    database_url: str = "postgresql+psycopg://lab:lab@localhost:6024/lab"
    vector_table: str = "documents"

    # Langfuse : lus aussi par le SDK via os.environ ; déclarés ici pour la validation et la doc.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"


settings = Settings()
