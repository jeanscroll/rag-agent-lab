"""Étape 10 : Azure AI Search, recherche hybride et filtrage par droits d'accès.

Objectif : remplacer pgvector par AI Search et appliquer un vrai « security trimming » :
chaque passage porte la liste des groupes autorisés, et la requête filtre sur les groupes
de l'utilisateur. C'est le cœur des offres « RAG sur SharePoint / Confluence ».

Consignes :
1. Créez un service Azure AI Search (niveau gratuit ou Basic) dans votre groupe de ressources.
2. Index (SDK azure-search-documents, SearchIndexClient) avec les champs :
   id (clé), content (searchable), content_vector (vecteur, dimension de vos embeddings),
   source, page, team (filtrables), group_ids (Collection(Edm.String), filtrable, non récupérable).
   Ajoutez une configuration sémantique (reranking) sur content.
3. Ingestion : réutilisez le découpage de l'étape 2 ; group_ids = [team] au départ,
   puis donnez à un document les groupes de DEUX équipes pour tester un partage.
4. Requête hybride : texte + requête vectorielle (k=50 si reranking sémantique),
   queryType « semantic », et filtre de sécurité :
   group_ids/any(g: search.in(g, 'groupeA,groupeB'))  avec vectorFilterMode = preFilter
   (en postFilter, le reranking reçoit moins de documents : mesurez la différence).
5. Simulez l'identité : une fonction user_groups(user_id) -> list[str] (table en dur),
   et le filtre est construit À PARTIR DE L'UTILISATEUR, jamais d'un champ envoyé par le client.
   Branchez-la dans l'API : c'est la correction de l'avertissement de sécurité de api.py.
6. Évaluation : ajoutez une option pour lancer le test avec pgvector ou AI Search ;
   ajoutez 3 questions « tentative d'accès » (l'utilisateur demande explicitement un
   document d'un autre groupe) : le score isolation doit rester à 1.

Terminé quand : isolation = 1 sur toutes les questions, y compris les tentatives d'accès,
et un comparatif pgvector / AI Search (hybride + sémantique) sur retrieval et fidélité.
Réflexion : pour SharePoint, d'où viendraient group_ids, et que se passe-t-il quand un
droit est retiré dans SharePoint (fréquence de synchronisation, suppression) ?

Lancer : uv run python -m lab.step10_ai_search
"""

import re
import uuid

from azure.core.credentials import AzureKeyCredential
from azure.identity import DefaultAzureCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import QueryType, VectorFilterMode, VectorizedQuery
from langchain_core.documents import Document

from lab.config import settings, structured_chat_model
from lab.step2_ingest import DOCS_DIR, get_embeddings, load_documents, split_documents
from lab.step3_rag import (
    PROMPT,
    REFUSAL,
    LlmAnswer,
    RagAnswer,
    build_citations,
    format_context,
)

SEMANTIC_CONFIG = "sem"
VECTOR_PROFILE = "hnsw-profile"
K_CANDIDATS = 50  # candidats du vecteur avant reranking sémantique

# Simulation de l'identité : qui appartient à quels groupes (à remplacer par Entra ID).
USER_GROUPS = {
    "alice": ["juridique"],
    "bob": ["numerique"],
    "carla": ["juridique", "direction"],
    "dan": ["direction"],
    "erin": ["test"],  # équipe de test : contient le PDF piégé (étape 11)
}

# Utilisateur représentatif de chaque équipe, pour l'évaluation.
TEAM_USER = {"juridique": "alice", "numerique": "bob", "direction": "dan", "test": "erin"}

# Documents partagés : groupes supplémentaires en plus de leur équipe d'origine.
SHARED_GROUPS = {
    "direction/cnil_rapport_annuel_2025.pdf": ["juridique"],
}

GROUP_RE = re.compile(r"^[a-z0-9_-]+$")


def _credential():
    """Entra ID (az login) si aucune clé n'est fournie : nécessaire quand les clés sont désactivées."""
    if settings.azure_search_key:
        return AzureKeyCredential(settings.azure_search_key)
    return DefaultAzureCredential()


def _index_client() -> SearchIndexClient:
    return SearchIndexClient(endpoint=settings.azure_search_endpoint, credential=_credential())


def _search_client() -> SearchClient:
    return SearchClient(
        endpoint=settings.azure_search_endpoint,
        index_name=settings.azure_search_index,
        credential=_credential(),
    )


def create_index() -> None:
    """Crée (ou met à jour) l'index avec ses champs, son vecteur et sa configuration sémantique."""
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SearchableField(name="content", type=SearchFieldDataType.String),
        SearchField(
            name="content_vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=settings.embedding_size,
            vector_search_profile_name=VECTOR_PROFILE,
        ),
        SimpleField(name="source", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="page", type=SearchFieldDataType.Int32),
        SimpleField(name="team", type=SearchFieldDataType.String, filterable=True),
        SearchField(
            name="group_ids",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            filterable=True,
            hidden=True,  # les droits ne sont jamais renvoyés aux clients
        ),
    ]
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
        profiles=[VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="hnsw")],
    )
    semantic_search = SemanticSearch(
        configurations=[
            SemanticConfiguration(
                name=SEMANTIC_CONFIG,
                prioritized_fields=SemanticPrioritizedFields(
                    content_fields=[SemanticField(field_name="content")]
                ),
            )
        ],
        default_configuration_name=SEMANTIC_CONFIG,
    )
    index = SearchIndex(
        name=settings.azure_search_index,
        fields=fields,
        vector_search=vector_search,
        semantic_search=semantic_search,
    )
    _index_client().create_or_update_index(index)
    print(f"Index « {settings.azure_search_index} » prêt.")


def ingest(batch_size: int = 16) -> int:
    """Découpe les PDF (étape 2), calcule les embeddings et envoie les passages avec leurs groupes."""
    chunks = split_documents(load_documents(DOCS_DIR))
    embeddings = get_embeddings()
    client = _search_client()
    total = 0
    failed: list[tuple[str, str | None]] = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        vectors = embeddings.embed_documents([c.page_content for c in batch])
        docs = []
        for chunk, vector in zip(batch, vectors, strict=True):
            source = chunk.metadata["source"]
            team = chunk.metadata["team"]
            # Clé stable : relancer l'ingestion met à jour les mêmes passages, sans doublon.
            key = uuid.uuid5(uuid.NAMESPACE_URL, f"{source}|{chunk.metadata['page']}|{chunk.metadata['start_index']}")
            docs.append(
                {
                    "id": key.hex,
                    "content": chunk.page_content,
                    "content_vector": vector,
                    "source": source,
                    "page": chunk.metadata["page"],
                    "team": team,
                    "group_ids": sorted({team, *SHARED_GROUPS.get(source, [])}),
                }
            )
        # Le SDK ne lève pas d'exception pour un document refusé : il faut lire chaque résultat.
        for result in client.upload_documents(documents=docs):
            if result.succeeded:
                total += 1
            else:
                failed.append((result.key, result.error_message))
    print(f"{total} passages indexés dans « {settings.azure_search_index} »."
          f" {len(failed)} échec(s).")
    for key, message in failed[:5]:
        print(f"  échec {key} : {message}")
    return total


def user_groups(user_id: str) -> list[str]:
    """Groupes de l'utilisateur. Inconnu = aucun groupe, donc aucun résultat."""
    return USER_GROUPS.get(user_id, [])


def security_filter(groups: list[str]) -> str:
    """Filtre OData : le passage doit partager au moins un groupe avec l'utilisateur."""
    for g in groups:
        if not GROUP_RE.match(g):
            raise ValueError(f"nom de groupe invalide : {g!r}")
    return f"group_ids/any(g: search.in(g, '{','.join(groups)}'))"


def search(question: str, user_id: str, k: int = 4, groups: list[str] | None = None) -> list[dict]:
    """Recherche hybride (texte + vecteur) avec reranking sémantique, filtrée par les droits de l'utilisateur.

    `groups` vient du jeton vérifié (étape 20) ; sans lui, la table USER_GROUPS sert de repli.
    """
    if groups is None:
        groups = user_groups(user_id)
    if not groups:
        return []
    vector = get_embeddings().embed_query(question)
    results = _search_client().search(
        search_text=question,
        vector_queries=[
            VectorizedQuery(vector=vector, k_nearest_neighbors=K_CANDIDATS, fields="content_vector")
        ],
        filter=security_filter(groups),
        vector_filter_mode=VectorFilterMode.PRE_FILTER,
        query_type=QueryType.SEMANTIC,
        semantic_configuration_name=SEMANTIC_CONFIG,
        select=["content", "source", "page", "team"],
        top=k,
    )
    return [
        {
            "source": r["source"],
            "page": r["page"],
            "extrait": r["content"][:300],
            "contenu": r["content"],
            "team": r["team"],
            "score": r.get("@search.reranker_score") or r["@search.score"],
        }
        for r in results
    ]


def retrieve_docs_for_user(
    question: str, user_id: str, k: int = 4, groups: list[str] | None = None
) -> list[Document]:
    """Passages accessibles à cet utilisateur, au format Document (droits appliqués par search())."""
    return [
        Document(
            page_content=r["contenu"],
            metadata={"source": r["source"], "page": r["page"], "team": r["team"]},
        )
        for r in search(question, user_id, k=k, groups=groups)
    ]


def retrieve_docs(question: str, team: str, k: int = 4) -> list[Document]:
    """Passages accessibles à l'utilisateur représentatif de l'équipe (évaluation)."""
    return retrieve_docs_for_user(question, TEAM_USER[team], k=k)


def answer_for_user(question: str, user_id: str, groups: list[str] | None = None) -> RagAnswer:
    """Réponse à partir des seuls passages accessibles à cet utilisateur (identité, pas équipe)."""
    docs = retrieve_docs_for_user(question, user_id, groups=groups)
    if not docs:
        return RagAnswer(reponse=REFUSAL, citations=[])
    llm_out: LlmAnswer = (PROMPT | structured_chat_model(LlmAnswer)).invoke(
        {"context": format_context(docs), "question": question}
    )
    return RagAnswer(reponse=llm_out.reponse, citations=build_citations(docs, llm_out.numeros))


def answer(question: str, team: str) -> RagAnswer:
    """Évaluation : même chaîne, avec l'utilisateur représentatif de l'équipe."""
    return answer_for_user(question, TEAM_USER[team])
