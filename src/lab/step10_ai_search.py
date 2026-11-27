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
"""


def create_index() -> None:
    raise NotImplementedError


def ingest() -> None:
    raise NotImplementedError


def user_groups(user_id: str) -> list[str]:
    raise NotImplementedError


def search(question: str, user_id: str, k: int = 4) -> list[dict]:
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
