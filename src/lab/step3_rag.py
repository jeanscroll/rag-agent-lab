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

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda, RunnablePassthrough
from langchain_mistralai import ChatMistralAI
from pydantic import BaseModel, Field

from lab.config import settings
from lab.step2_ingest import get_store

K = 4
REFUSAL = "Je ne trouve pas cette information dans les documents"


class Citation(BaseModel):
    source: str
    page: int


class RagAnswer(BaseModel):
    """Ce que renvoie la chaîne : la réponse et les sources réellement utilisées."""

    reponse: str
    citations: list[Citation] = Field(default_factory=list)


class LlmAnswer(BaseModel):
    """Ce que renvoie le modèle : la réponse et les numéros [n] qu'il a utilisés.

    Le modèle n'écrit pas la source ni la page lui-même : le code les retrouve
    dans les passages récupérés, pour qu'aucune citation ne soit inventée.
    """

    reponse: str = Field(description="Réponse en français, uniquement d'après le contexte.")
    numeros: list[int] = Field(
        description="Numéros [n] des passages utilisés pour répondre. Liste vide si le contexte ne répond pas."
    )


SYSTEM_PROMPT = (
    "Tu réponds en français, UNIQUEMENT à partir du contexte fourni. "
    "Cite dans ta réponse les passages utilisés avec leur numéro [n]. "
    f"Si le contexte ne contient pas la réponse, réponds exactement : « {REFUSAL} » "
    "et renvoie une liste vide de numéros."
)

PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "Contexte :\n{context}\n\nQuestion : {question}"),
    ]
)


def format_context(docs: list[Document]) -> str:
    """Passages numérotés : [1] (source, p. N) texte."""
    if not docs:
        return "(aucun passage trouvé)"
    return "\n\n".join(
        f"[{i}] ({d.metadata['source']}, p. {d.metadata['page']}) {d.page_content}"
        for i, d in enumerate(docs, start=1)
    )


def build_citations(docs: list[Document], numeros: list[int]) -> list[Citation]:
    """Traduit les numéros [n] du modèle en (source, page) des passages réels, sans doublon.

    Deux passages peuvent venir de la même page : on ne cite la page qu'une fois.
    """
    citations: list[Citation] = []
    for n in sorted(set(numeros)):
        if 1 <= n <= len(docs):  # ignore les numéros inventés par le modèle
            meta = docs[n - 1].metadata
            citation = Citation(source=meta["source"], page=meta["page"])
            if citation not in citations:
                citations.append(citation)
    return citations


def build_rag_chain(team: str | None = None) -> Runnable:
    """Retourne la chaîne question -> RagAnswer, restreinte à une équipe si `team` est fourni."""
    search_kwargs: dict = {"k": K}
    if team:
        search_kwargs["filter"] = {"team": team}
    retriever = get_store().as_retriever(search_kwargs=search_kwargs)

    llm = ChatMistralAI(
        model=settings.chat_model,
        api_key=settings.mistral_api_key,
        temperature=0,
    ).with_structured_output(LlmAnswer)

    def generate(state: dict) -> LlmAnswer:
        # Aucun passage autorisé (hors corpus, ou autre équipe) : pas d'appel au modèle.
        if not state["docs"]:
            return LlmAnswer(reponse=REFUSAL, numeros=[])
        return (PROMPT | llm).invoke({"context": state["context"], "question": state["question"]})

    def to_answer(state: dict) -> RagAnswer:
        llm_out: LlmAnswer = state["llm_out"]
        return RagAnswer(
            reponse=llm_out.reponse,
            citations=build_citations(state["docs"], llm_out.numeros),
        )

    return (
        RunnablePassthrough.assign(docs=RunnableLambda(lambda x: retriever.invoke(x["question"])))
        .assign(context=RunnableLambda(lambda x: format_context(x["docs"])))
        .assign(llm_out=RunnableLambda(generate))
        | RunnableLambda(to_answer)
    )


# (question, équipe, attendu) : on vérifie les 3 cas de la consigne, plus le filtre.
TESTS = [
    ("Quelles recommandations la CNIL donne-t-elle pour les mots de passe ?", "juridique", "dans le corpus"),
    ("Quels sont les principaux enjeux de l'IA dans les administrations ?", "numerique", "dans le corpus"),
    ("Quelles sont les principales missions de la CNIL ?", "direction", "dans le corpus"),
    ("Quelle est la capitale de l'Australie ?", "juridique", "hors corpus"),
    ("Quels sont les gains de temps mesurés grâce à l'IA pour les acheteurs publics ?", "juridique", "autre équipe : aucune source numerique"),
]


def main() -> None:
    for question, team, attendu in TESTS:
        answer = build_rag_chain(team).invoke({"question": question})
        assert isinstance(answer, RagAnswer)
        print(f"Q [{team}] ({attendu}) : {question}")
        print(f"  réponse : {answer.reponse}")
        for c in answer.citations:
            print(f"  source  : {c.source}, p. {c.page}")
        if not answer.citations:
            print("  source  : aucune")
        print()


if __name__ == "__main__":
    main()
