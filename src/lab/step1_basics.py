"""Étape 1 : les bases de LangChain.

Objectif : poser une question à un modèle et récupérer une réponse STRUCTURÉE.

Consignes :
1. Créez le modèle de chat (ChatMistralAI, paquet langchain-mistralai) à partir de `settings`.
2. Écrivez un ChatPromptTemplate avec un message système (rôle, ton, « réponds en français »)
   et un message utilisateur contenant la variable {question}.
3. Définissez le modèle Pydantic `Answer` : réponse (str), confiance (float entre 0 et 1),
   sujets (list[str]).
4. Utilisez `model.with_structured_output(Answer)` et enchaînez : `prompt | structured_model`.
5. Testez 3 questions dans `main()` et affichez les objets obtenus.

Équivalent Langflow : bloc Prompt -> bloc Model -> bloc Structured Output.
Terminé quand : les 3 réponses sont des objets `Answer` valides.
Bonus : comparez `mistral-small-latest` et `mistral-large-latest` (qualité, latence).
"""

from pydantic import BaseModel


class Answer(BaseModel):
    # TODO : champs réponse, confiance, sujets (avec descriptions Field(...))
    pass


def build_chain():
    """Retourne la chaîne prompt | modèle structuré."""
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
