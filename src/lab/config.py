"""Configuration centralisée, lue depuis .env.

Consigne : complétez la classe Settings avec pydantic-settings pour qu'elle lise
toutes les variables de .env.example. Les autres modules importent `settings`
et ne lisent jamais os.environ directement.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mistral_api_key: str = ""
    chat_model: str = "mistral-small-latest"
    embedding_model: str = "mistral-embed"
    embedding_size: int = 1024
    database_url: str = "postgresql+psycopg://lab:lab@localhost:6024/lab"
    vector_table: str = "documents"
    # TODO : ajoutez les variables Langfuse (le SDK les lit aussi tout seul depuis l'environnement).


settings = Settings()
