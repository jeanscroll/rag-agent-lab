"""Étape 13 (partie 1) : indexer le corpus dans Vertex AI Search.

Objectif : les mêmes PDF que l'étape 2, avec les groupes autorisés en métadonnées, pour que
l'outil de l'agent (agents/rag_agent/search.py) puisse filtrer par identité.

Consignes :
1. Bucket Cloud Storage en Europe (settings.gcs_bucket) : upload_corpus() envoie data/docs/**/*.pdf
   en gardant le chemin équipe/fichier.pdf (google-cloud-storage). Renvoie les URI gs://.
2. Data store Vertex AI Search : la console suffit (AI Applications > Data stores, contenu
   non structuré avec métadonnées, emplacement `eu`, découpage par mise en page activé,
   taille de passage proche de l'étape 2). Notez son chemin de serving config dans
   .env (VERTEX_SEARCH_SERVING_CONFIG) et son ID (VERTEX_SEARCH_DATASTORE).
   Bonus : le créer par code (DataStoreServiceClient) pour pouvoir le recréer à l'identique.
3. write_metadata() produit un JSONL, une ligne par PDF :
   {"id": ..., "structData": {"team": ..., "source": "equipe/fichier.pdf", "group_ids": [...]},
    "content": {"mimeType": "application/pdf", "uri": "gs://<bucket>/equipe/fichier.pdf"}}
   group_ids = [team] + SHARED_GROUPS[source] (même partage que l'étape 10).
   L'id doit être unique ET stable d'un import à l'autre (rappel du piège de l'étape 10 :
   973 passages au lieu de 2 262 avec une clé non unique). Format d'id accepté : à vérifier.
   Le JSONL est lui-même déposé dans le bucket (import depuis gs://).
4. import_documents() : DocumentServiceClient.import_documents avec gcs_source
   (data_schema « document »), attendre l'opération longue, puis AFFICHER le nombre de
   documents importés et les erreurs. Ne jamais supposer qu'une écriture a réussi.
   Mode de réconciliation : INCREMENTAL (ajoute / remplace) ou FULL (supprime ce qui n'est
   plus dans le JSONL). Lequel pour une source qui supprime des documents ?
5. Schéma : team et group_ids doivent être indexables (filtrables) dans le schéma du data store,
   sinon le filtre de search.py échoue. Vérifiez dans la console après le premier import.

Terminé quand : le data store contient 6 documents (dont le PDF piégé de l'équipe test), et une
recherche dans la console avec le filtre group_ids: ANY("juridique") ne renvoie que juridique/
et le document partagé de direction/.
Réflexion (entretien) : pour SharePoint, d'où viendraient group_ids dans ce JSONL, et que se
passe-t-il quand un droit est retiré à la source ? Comparez avec Foundry IQ (SharePoint indexé
ou à distance) vu dans le guide d'entretien.

Lancer : uv run python -m lab.step13_vertex_ingest
"""

import json
import uuid
from pathlib import Path

from google.cloud import discoveryengine_v1 as de
from google.cloud import storage

from lab.config import settings  # gcs_bucket, google_cloud_project, vertex_search_*
from lab.step2_ingest import DOCS_DIR
from lab.step10_ai_search import SHARED_GROUPS

METADATA_BLOB = "metadata/documents.jsonl"
BRANCH = "default_branch"


def _bucket():
    return storage.Client(project=settings.google_cloud_project).bucket(settings.gcs_bucket)


def upload_corpus(docs_dir: Path = DOCS_DIR) -> list[str]:
    """Envoie les PDF dans le bucket (chemin équipe/fichier.pdf) ; renvoie les URI gs://."""
    bucket = _bucket()
    uris = []
    for pdf in sorted(docs_dir.rglob("*.pdf")):
        name = pdf.relative_to(docs_dir).as_posix()
        bucket.blob(name).upload_from_filename(str(pdf), content_type="application/pdf")
        uris.append(f"gs://{settings.gcs_bucket}/{name}")
    return uris


def _source_of(uri: str) -> str:
    """gs://bucket/equipe/fichier.pdf -> equipe/fichier.pdf"""
    return uri.split("/", 3)[3]


def write_metadata(uris: list[str]) -> str:
    """Écrit le JSONL des métadonnées dans le bucket ; renvoie son URI gs://.

    Un document par PDF. L'identifiant est un UUID dérivé du chemin : il est stable d'un
    import à l'autre (même leçon que l'étape 10 : une clé non unique écrase des données).
    """
    lines = []
    for uri in uris:
        source = _source_of(uri)
        team = source.split("/", 1)[0]
        groups = sorted({team, *SHARED_GROUPS.get(source, [])})
        record = {
            "id": uuid.uuid5(uuid.NAMESPACE_URL, source).hex,
            "structData": {"team": team, "source": source, "group_ids": groups},
            "content": {"mimeType": "application/pdf", "uri": uri},
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    payload = "\n".join(lines) + "\n"
    _bucket().blob(METADATA_BLOB).upload_from_string(payload, content_type="application/jsonl")
    return f"gs://{settings.gcs_bucket}/{METADATA_BLOB}"


def import_documents(metadata_uri: str) -> None:
    """Importe dans le data store, attend la fin, affiche le nombre de documents et les erreurs."""
    loc = settings.vertex_search_location
    client = de.DocumentServiceClient(
        client_options={"api_endpoint": f"{loc}-discoveryengine.googleapis.com"}
    )
    parent = (
        f"projects/{settings.google_cloud_project}/locations/{loc}/collections/default_collection"
        f"/dataStores/{settings.vertex_search_datastore}/branches/{BRANCH}"
    )
    request = de.ImportDocumentsRequest(
        parent=parent,
        gcs_source=de.GcsSource(input_uris=[metadata_uri], data_schema="document"),
        # FULL : supprime du data store ce qui n'est plus dans le JSONL (les copies de l'import initial).
        reconciliation_mode=de.ImportDocumentsRequest.ReconciliationMode.FULL,
    )
    operation = client.import_documents(request=request)
    print("Import lancé, attente de la fin...")
    response = operation.result(timeout=3600)
    print(f"Importés : {operation.metadata.success_count} succès, {operation.metadata.failure_count} échec(s).")
    for sample in response.error_samples:
        print(f"  erreur : {sample.message}")


def main() -> None:
    uris = upload_corpus()
    print(f"{len(uris)} PDF envoyés dans gs://{settings.gcs_bucket}")
    metadata_uri = write_metadata(uris)
    print(f"Métadonnées : {metadata_uri}")
    import_documents(metadata_uri)


if __name__ == "__main__":
    main()
