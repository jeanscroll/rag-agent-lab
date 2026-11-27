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

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from langchain_mistralai import ChatMistralAI
from pydantic import BaseModel, Field

from lab.config import settings


class Answer(BaseModel):
    reponse: str = Field(description="La réponse à la question, en français.")
    confiance: float = Field(
        ge=0.0,
        le=1.0,
        description="Niveau de confiance dans la réponse, entre 0 (incertain) et 1 (certain).",
    )
    sujets: list[str] = Field(description="Les grands thèmes abordés par la question.")


SYSTEM_PROMPT = (
    "Tu es un assistant pédagogique et précis. Réponds toujours en français. "
    "Si tu n'es pas sûr de ta réponse, baisse la confiance en conséquence."
)

PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "{question}"),
    ]
)


def build_chain() -> Runnable:
    """Retourne la chaîne prompt | modèle structuré."""
    model = ChatMistralAI(
        model=settings.chat_model,
        api_key=settings.mistral_api_key,
        temperature=0,
    )
    structured_model = model.with_structured_output(Answer)
    return PROMPT | structured_model


QUESTIONS = [
    "Qu'est-ce que LangChain ?",
    "Quelle est la capitale de l'Australie ?",
    "Qu'est-ce que pgvector et à quoi sert-il ?",
]


def main() -> None:
    chain = build_chain()
    for question in QUESTIONS:
        answer = chain.invoke({"question": question})
        assert isinstance(answer, Answer)
        print(f"Q : {question}")
        print(f"  réponse   : {answer.reponse}")
        print(f"  confiance : {answer.confiance:.2f}")
        print(f"  sujets    : {', '.join(answer.sujets)}\n")


if __name__ == "__main__":
    main()
