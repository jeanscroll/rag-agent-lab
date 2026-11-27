"""Étape 2 : ingestion documentaire dans pgvector.

Objectif : transformer les PDF de data/docs/ en morceaux indexés avec métadonnées.

Consignes :
1. Chargez chaque PDF (PyPDFLoader, paquet langchain-community) : un Document par page,
   avec metadata["source"] et metadata["page"].
2. Ajoutez une métadonnée "team" (ex. selon le sous-dossier data/docs/<equipe>/) :
   elle servira au filtrage par équipe à l'étape 3.
3. Découpez avec RecursiveCharacterTextSplitter (essayez chunk_size 800 / overlap 100,
   puis 400 / 50 : notez l'effet sur la pertinence à l'étape 3).
4. Embeddings : MistralAIEmbeddings (taille 1024).
5. Stockage : PGEngine.from_connection_string(url=settings.database_url),
   engine.init_vectorstore_table(table_name=..., vector_size=...) une seule fois,
   puis PGVectorStore.create_sync(engine=..., table_name=..., embedding_service=...)
   et store.add_documents(chunks).
6. Vérifiez : store.similarity_search("une question", k=4) renvoie des passages cohérents.

Équivalent Langflow : File -> Split Text -> Embeddings -> Vector Store.
Terminé quand : la table est remplie et la recherche renvoie des passages pertinents.
Bonus : rendez l'ingestion idempotente (ne pas réindexer un fichier inchangé, via un hash).
Bonus 2 : PDF scanné -> passez par Mistral OCR avant le découpage.
"""

from pathlib import Path

DOCS_DIR = Path("data/docs")


def load_documents(docs_dir: Path):
    raise NotImplementedError


def split_documents(docs):
    raise NotImplementedError


def get_store():
    """Retourne le PGVectorStore (réutilisé par les étapes 3 à 6)."""
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
