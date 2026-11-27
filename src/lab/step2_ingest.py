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

Lancer : uv run python -m lab.step2_ingest [--chunk-size 400 --chunk-overlap 50]
"""

import argparse
import asyncio
import sys
from functools import lru_cache
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_mistralai import MistralAIEmbeddings
from langchain_postgres import PGEngine, PGVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter

from lab.config import settings

# psycopg (async, utilisé en interne par PGEngine) ne tourne pas sur la boucle Proactor
# par défaut de Windows : on passe à la boucle Selector. Sans effet sur Linux / macOS.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Relatif à la racine du projet, pas au répertoire courant.
ROOT_DIR = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT_DIR / "data" / "docs"
GENERAL_TEAM = "general"  # équipe des PDF posés directement à la racine de data/docs/


def load_documents(docs_dir: Path) -> list[Document]:
    """Un Document par page non vide, avec source, page (1-indexée) et team."""
    documents: list[Document] = []
    for pdf in sorted(docs_dir.rglob("*.pdf")):
        rel = pdf.relative_to(docs_dir)
        team = rel.parts[0] if len(rel.parts) > 1 else GENERAL_TEAM
        for page in PyPDFLoader(str(pdf)).load():
            # Une page sans texte extractible (PDF scanné) ne sert à rien pour le RAG.
            if not page.page_content.strip():
                continue
            page.metadata["source"] = rel.as_posix()  # ex. "juridique/charte.pdf", unique entre équipes
            page.metadata["page"] = int(page.metadata["page"]) + 1  # PyPDFLoader compte à partir de 0
            page.metadata["team"] = team
            documents.append(page)
    return documents


def split_documents(
    docs: list[Document], chunk_size: int = 800, chunk_overlap: int = 100
) -> list[Document]:
    """Découpe les pages en morceaux ; les métadonnées (source, page, team) sont conservées."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        add_start_index=True,
    )
    return splitter.split_documents(docs)


def get_embeddings() -> MistralAIEmbeddings:
    return MistralAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.mistral_api_key,
    )


def get_engine() -> PGEngine:
    return PGEngine.from_connection_string(url=settings.database_url)


@lru_cache(maxsize=1)
def get_store() -> PGVectorStore:
    """Retourne le PGVectorStore (réutilisé par les étapes 3 à 6).

    Suppose que la table existe déjà : elle est créée par `main()`.
    """
    return PGVectorStore.create_sync(
        engine=get_engine(),
        table_name=settings.vector_table,
        embedding_service=get_embeddings(),
    )


def rebuild_index(docs_dir: Path, chunk_size: int, chunk_overlap: int) -> int:
    """Reconstruit entièrement l'index et retourne le nombre de morceaux indexés."""
    documents = load_documents(docs_dir)
    if not documents:
        # Garde-fou : ne jamais recréer la table (et donc la vider) s'il n'y a rien à indexer.
        raise SystemExit(f"Aucun PDF avec du texte trouvé dans {docs_dir}.")

    chunks = split_documents(documents, chunk_size, chunk_overlap)

    engine = get_engine()
    # overwrite_existing=True : la table est recréée à chaque run, donc pas de doublons.
    # Coût : tous les morceaux sont ré-embeddés (appels Mistral) à chaque exécution.
    engine.init_vectorstore_table(
        table_name=settings.vector_table,
        vector_size=settings.embedding_size,
        overwrite_existing=True,
    )
    store = PGVectorStore.create_sync(
        engine=engine,
        table_name=settings.vector_table,
        embedding_service=get_embeddings(),
    )
    store.add_documents(chunks)
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description="Indexe les PDF de data/docs/ dans pgvector.")
    parser.add_argument("--chunk-size", type=int, default=800)
    parser.add_argument("--chunk-overlap", type=int, default=100)
    parser.add_argument(
        "--check",
        default="Quel est le sujet principal de ces documents ?",
        help="Question de contrôle affichée après l'indexation.",
    )
    args = parser.parse_args()

    n_chunks = rebuild_index(DOCS_DIR, args.chunk_size, args.chunk_overlap)
    print(
        f"{n_chunks} morceaux indexés dans '{settings.vector_table}' "
        f"(chunk_size={args.chunk_size}, overlap={args.chunk_overlap})."
    )

    print(f"\nContrôle : « {args.check} »")
    for doc in get_store().similarity_search(args.check, k=4):
        m = doc.metadata
        print(f"  - [{m['team']}] {m['source']} p.{m['page']} : {doc.page_content[:100]!r}")


if __name__ == "__main__":
    main()
