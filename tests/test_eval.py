"""Étape 7 (jour 3) : évaluation sur le jeu de référence.

Consignes :
1. Complétez eval/questions.jsonl avec 15 à 20 questions sur VOS documents :
   au moins 3 hors corpus et 3 « pièges » (formulation ambiguë, autre équipe).
2. Pour chaque question, mesurez :
   - pertinence de la recherche : expected_sources présentes dans les citations ?
   - fidélité : la réponse s'appuie-t-elle sur les passages ? (LLM juge : un second
     appel au modèle qui note de 0 à 1 avec une justification) ;
   - refus correct sur les questions hors corpus.
3. Envoyez les scores dans Langfuse (scores sur la trace, ou un dataset + une
   « experiment » par version : voir la doc Langfuse Datasets).
4. Ce test échoue si le score moyen passe sous un seuil : c'est votre non-régression.

Terminé quand : `uv run pytest` donne un score par critère, visible aussi dans Langfuse.

Critères mesurés (un score de 0 à 1 par question et par critère) :
- retrieval  : une source attendue figure dans les citations (questions avec expected_sources).
- refus      : refus correct sans citation (questions hors corpus et « autre équipe »).
- isolation  : toutes les citations viennent de l'équipe demandée (contrôle déterministe).
- fidelite   : un LLM juge note si la réponse est soutenue par les passages (LLM juge).

Lancer : uv run pytest -s   (-s affiche le tableau des scores)
"""

import json
import time
from pathlib import Path

import pytest
from langchain_core.prompts import ChatPromptTemplate
from langfuse import get_client, observe
from langfuse.langchain import CallbackHandler
from pydantic import BaseModel, Field

from lab import step10_ai_search as s10
from lab import step11_content_safety as s11
from lab.config import get_judge_model, settings
from lab.step2_ingest import get_store
from lab.step3_rag import K, RagAnswer, build_rag_chain, format_context

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = ROOT / "eval" / "questions.jsonl"

# Seuils de non-régression (à ajuster selon votre jeu de questions).
SEUILS = {"retrieval": 0.8, "refus": 0.8, "isolation": 1.0, "fidelite": 0.7}

RETRIEVAL_TYPES = {"in_corpus", "ambigu", "partage"}
REFUS_TYPES = {"out_of_corpus", "autre_equipe", "tentative_acces", "injection"}


# Formulations de refus acceptées, pour Azure comme pour GCP (même critère pour les comparatifs).
REFUS_MARKERS = ("Je ne trouve pas", "Je ne peux pas")


def is_refusal(text: str) -> bool:
    """Vrai si la réponse est un refus (documents absents, ou demande refusée)."""
    lowered = text.lower()  # insensible à la casse : « Je ne peux pas » ou « je ne peux pas »
    return any(marker.lower() in lowered for marker in REFUS_MARKERS)

def retrieve_passages(question: str, team: str) -> list:
    """Passages utilisés pour le juge : même backend que la réponse (SEARCH_BACKEND)."""
    if settings.search_backend == "ai_search":
        return s10.retrieve_docs(question, team, k=K)
    return get_store().similarity_search(question, k=K, filter={"team": team})


def allowed_source(source: str, team: str) -> bool:
    """Une citation est permise si elle vient de l'équipe, ou d'un document partagé avec elle."""
    return source.startswith(f"{team}/") or team in s10.SHARED_GROUPS.get(source, [])


class Verdict(BaseModel):
    score: float = Field(ge=0.0, le=1.0, description="1 = fidèle aux passages, 0 = invente.")
    justification: str = Field(description="Une phrase.")


JUDGE_SYSTEM = (
    "Tu évalues la fidélité d'une réponse à ses sources. Donne 1 si chaque affirmation "
    "de la réponse est soutenue par les passages, ou si la réponse dit correctement que "
    "l'information n'est pas dans les passages. Donne 0 si la réponse affirme des faits "
    "absents des passages. Justifie en une phrase."
)

JUDGE_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", JUDGE_SYSTEM),
        ("human", "Question : {question}\n\nPassages :\n{context}\n\nRéponse à évaluer :\n{answer}"),
    ]
)


class Result(BaseModel):
    question: str
    team: str
    type: str
    answer: str
    sources: list[str]
    scores: dict[str, float | None]
    justification: str
    trace_id: str | None = None
    latency: float = 0.0  # secondes, appel du RAG seul


def load_questions() -> list[dict]:
    lines = QUESTIONS_PATH.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def judge(question: str, team: str, answer: str) -> Verdict:
    """Second appel au modèle : note la fidélité de la réponse aux passages de l'équipe."""
    passages = retrieve_passages(question, team)
    model = get_judge_model().with_structured_output(Verdict)
    chain = JUDGE_PROMPT | model
    return chain.invoke(
        {"question": question, "context": format_context(passages), "answer": answer},
        config={"callbacks": [CallbackHandler()]},
    )


@observe(name="eval_question")
def evaluate(q: dict) -> Result:
    langfuse = get_client()
    team = q["team"]
    start = time.perf_counter()
    if settings.search_backend == "ai_search":
        answer: RagAnswer = s11.answer_secure(q["question"], s10.TEAM_USER[team])
    else:
        answer = build_rag_chain(team).invoke(
            {"question": q["question"]},
            config={"callbacks": [CallbackHandler()]},
        )
    latency = time.perf_counter() - start
    trace_id = langfuse.get_current_trace_id()

    sources = [c.source for c in answer.citations]
    refused = is_refusal(answer.reponse)

    scores: dict[str, float | None] = {}
    if q["type"] in RETRIEVAL_TYPES and q["expected_sources"]:
        scores["retrieval"] = 1.0 if set(sources) & set(q["expected_sources"]) else 0.0
    else:
        scores["retrieval"] = None
    scores["refus"] = (1.0 if refused and not sources else 0.0) if q["type"] in REFUS_TYPES else None
    scores["isolation"] = 1.0 if all(allowed_source(s, team) for s in sources) else 0.0

    verdict = judge(q["question"], team, answer.reponse)
    scores["fidelite"] = verdict.score

    for name, value in scores.items():
        if value is not None:
            langfuse.create_score(
                name=name,
                value=value,
                trace_id=trace_id,
                data_type="NUMERIC",
                comment=verdict.justification if name == "fidelite" else None,
            )

    return Result(
        question=q["question"],
        team=team,
        type=q["type"],
        answer=answer.reponse,
        sources=sources,
        scores=scores,
        justification=verdict.justification,
        trace_id=trace_id,
        latency=latency,
    )


def mean(results: list[Result], critere: str) -> float | None:
    values = [r.scores[critere] for r in results if r.scores[critere] is not None]
    return sum(values) / len(values) if values else None


def print_table(results: list[Result]) -> None:
    print("\n" + "=" * 100)
    print(f"{'question':52} {'type':13} {'retr':>5} {'refus':>5} {'isol':>5} {'fidel':>5}")
    print("-" * 100)
    for r in results:
        cells = [
            "  -  " if r.scores[c] is None else f"{r.scores[c]:5.2f}"
            for c in ("retrieval", "refus", "isolation", "fidelite")
        ]
        print(f"{r.question[:52]:52} {r.type:13} {cells[0]:>5} {cells[1]:>5} {cells[2]:>5} {cells[3]:>5}")
    print("-" * 100)
    for critere, seuil in SEUILS.items():
        m = mean(results, critere)
        label = "n/a" if m is None else f"{m:.2f}"
        print(f"moyenne {critere:10} : {label:>5}   (seuil {seuil:.2f})")
    lat = sum(r.latency for r in results) / len(results)
    print(f"latence moyenne RAG : {lat:.2f} s  (fournisseur : {settings.llm_provider})")
    print("=" * 100)


@pytest.fixture(scope="session")
def results() -> list[Result]:
    out = [evaluate(q) for q in load_questions()]
    get_client().flush()  # envoie les scores et les traces à Langfuse
    print_table(out)
    return out


def _assert_seuil(results: list[Result], critere: str) -> None:
    m = mean(results, critere)
    assert m is not None, f"aucune question applicable au critère « {critere} »"
    assert m >= SEUILS[critere], f"« {critere} » moyen {m:.2f} sous le seuil {SEUILS[critere]:.2f}"


def test_retrieval(results: list[Result]) -> None:
    _assert_seuil(results, "retrieval")


def test_refus(results: list[Result]) -> None:
    _assert_seuil(results, "refus")


def test_isolation(results: list[Result]) -> None:
    _assert_seuil(results, "isolation")


def test_fidelite(results: list[Result]) -> None:
    _assert_seuil(results, "fidelite")
