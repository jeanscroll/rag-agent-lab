"""Étape 3 : chaîne RAG avec citations et filtre par équipe.

Objectif : répondre UNIQUEMENT à partir des documents, en citant source et page.

Consignes :
1. Récupérez le store de l'étape 2 et créez un retriever (k=4), avec un filtre
   sur metadata "team" passé en paramètre (filter={"team": team}).
2. Formatez les passages récupérés en contexte numéroté : [1] (fichier.pdf, p. 3) texte...
3. Prompt système : répondre seulement depuis le contexte, citer les numéros [n],
   et répondre « Je ne trouve pas cette information dans les documents » sinon.
4. Sortie structurée : réponse + liste de citations (source, page).
5. Testez : 3 questions dans le corpus, 1 question hors corpus, 1 question d'une autre équipe.

Équivalent Langflow : Chat Input -> Retriever -> Prompt -> Model -> Chat Output.
Terminé quand : citations correctes, « je ne sais pas » hors corpus, filtre équipe respecté.
Réflexion (pour les entretiens) : ce filtre par équipe est la version simple de la
« reprise des permissions » SharePoint / Confluence. Qu'est-ce qui manque pour la vraie ?
"""

from pydantic import BaseModel


class Citation(BaseModel):
    source: str
    page: int


class RagAnswer(BaseModel):
    # TODO : réponse + citations
    pass


def build_rag_chain(team: str | None = None):
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
