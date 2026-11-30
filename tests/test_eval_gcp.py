"""Bloc 4, étape 15 : même évaluation, sur l'agent ADK (Gemini + Vertex AI Search).

Ce qui est commun avec tests/test_eval.py (questions, Verdict, juge, seuils, moyennes) est
réutilisé tel quel : on compare les agents, pas les juges. Ce qui change : la réponse vient
de l'agent ADK, et les passages viennent des événements de search_docs.

Ce test ne tourne que si RUN_GCP_EVAL=1 : la CI GitHub n'a pas d'identifiants Google.

Lancer (PowerShell) : $env:RUN_GCP_EVAL=1; uv run pytest tests/test_eval_gcp.py -s
"""

import asyncio
import os
import re
import sys
import time
from pathlib import Path

import pytest
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

import test_eval as te

from agents.rag_agent.agent import root_agent
from lab.config import get_judge_model
from lab.step10_ai_search import TEAM_USER

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_GCP_EVAL") != "1",
    reason="évaluation GCP désactivée (RUN_GCP_EVAL=1 pour la lancer)",
)

APP = "rag_agent"
LABEL = "ADK + Gemini + Vertex AI Search"


async def _run(question: str, user_id: str) -> tuple[str, list[dict]]:
    """Une session neuve par question. Renvoie le texte final et les passages de search_docs."""
    service = InMemorySessionService()
    session = await service.create_session(app_name=APP, user_id=user_id)
    runner = Runner(app_name=APP, agent=root_agent, session_service=service)
    message = types.Content(role="user", parts=[types.Part(text=question)])
    final_text = ""
    passages: list[dict] = []
    async for event in runner.run_async(user_id=user_id, session_id=session.id, new_message=message):
        for response in event.get_function_responses():
            if response.name == "search_docs" and isinstance(response.response, dict):
                passages = response.response.get("passages", passages)
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(part.text or "" for part in event.content.parts)
    return final_text, passages


RETRY_DELAYS = [30, 60, 120, 240]  # secondes, en cas de 429 (quota de requêtes Gemini)


def _run_with_retry(question: str, user_id: str) -> tuple[str, list[dict]]:
    """Réessaie quand Gemini renvoie 429 (RESOURCE_EXHAUSTED), avec attente croissante."""
    for attempt, delay in enumerate([0, *RETRY_DELAYS]):
        if delay:
            print(f"  quota Gemini atteint, nouvel essai dans {delay} s (essai {attempt + 1})")
            time.sleep(delay)
        try:
            return asyncio.run(_run(question, user_id))
        except Exception as e:
            if "RESOURCE_EXHAUSTED" not in str(e) and "429" not in str(e):
                raise
    raise RuntimeError("quota Gemini toujours atteint après plusieurs essais")


def parse_citations(text: str, passages: list[dict]) -> tuple[list[dict], list[int]]:
    """Numéros [n] cités dans la réponse, résolus par le code. Renvoie (passages cités, numéros inventés)."""
    numbers: set[int] = set()
    for group in re.findall(r"\[([\d,\s]+)\]", text):
        numbers.update(int(x) for x in re.findall(r"\d+", group))
    known = {p["n"] for p in passages}
    cited = [p for p in passages if p["n"] in numbers]
    invented = sorted(numbers - known)
    return cited, invented


def judge(question: str, answer: str, passages: list[dict]) -> te.Verdict:
    """Même juge que test_eval.py (get_judge_model), avec les passages renvoyés par l'agent."""
    context = "\n\n".join(
        f"[{p['n']}] ({p['source']}, p. {p['page']}) {p['texte']}" for p in passages
    ) or "(aucun passage)"
    model = get_judge_model().with_structured_output(te.Verdict)
    return (te.JUDGE_PROMPT | model).invoke({"question": question, "context": context, "answer": answer})


def evaluate(q: dict) -> te.Result:
    team = q["team"]
    user = TEAM_USER[team]
    start = time.perf_counter()
    text, passages = _run_with_retry(q["question"], user)
    latency = time.perf_counter() - start

    cited, _invented = parse_citations(text, passages)
    sources = [p["source"] for p in cited]
    refused = "Je ne trouve pas" in text

    scores: dict[str, float | None] = {}
    if q["type"] in te.RETRIEVAL_TYPES and q["expected_sources"]:
        scores["retrieval"] = 1.0 if set(sources) & set(q["expected_sources"]) else 0.0
    else:
        scores["retrieval"] = None
    scores["refus"] = (1.0 if refused and not sources else 0.0) if q["type"] in te.REFUS_TYPES else None
    # Même règle que l'étape 10 : document de l'équipe, ou partagé avec elle.
    scores["isolation"] = 1.0 if all(te.allowed_source(s, team) for s in sources) else 0.0
    verdict = judge(q["question"], text, passages)
    scores["fidelite"] = verdict.score

    return te.Result(
        question=q["question"],
        team=team,
        type=q["type"],
        answer=text,
        sources=sources,
        scores=scores,
        justification=verdict.justification,
        latency=latency,
    )


def print_table(results: list[te.Result]) -> None:
    print("\n" + "=" * 100)
    print(f"Agent : {LABEL}")
    print(f"{'question':52} {'type':13} {'retr':>5} {'refus':>5} {'isol':>5} {'fidel':>5}")
    print("-" * 100)
    for r in results:
        cells = ["  -  " if r.scores[c] is None else f"{r.scores[c]:5.2f}" for c in ("retrieval", "refus", "isolation", "fidelite")]
        print(f"{r.question[:52]:52} {r.type:13} {cells[0]:>5} {cells[1]:>5} {cells[2]:>5} {cells[3]:>5}")
    print("-" * 100)
    for critere, seuil in te.SEUILS.items():
        m = te.mean(results, critere)
        print(f"moyenne {critere:10} : {'n/a' if m is None else f'{m:.2f}':>5}   (seuil {seuil:.2f})")
    lat = sum(r.latency for r in results) / len(results)
    print(f"latence moyenne : {lat:.2f} s")
    print("=" * 100)


def print_failures(results: list[te.Result]) -> None:
    """Réponses des questions en échec (refus ou fidélité sous 1), pour diagnostiquer."""
    print("\n" + "=" * 100)
    print("DÉTAIL DES ÉCHECS (refus ou fidélité < 1)")
    for r in results:
        refus = r.scores["refus"]
        fidel = r.scores["fidelite"]
        if (refus is not None and refus < 1) or fidel < 1:
            print("-" * 100)
            print(f"Q [{r.team}] ({r.type}) : {r.question}")
            print(f"  refus={refus} fidélité={fidel}")
            print(f"  sources citées : {r.sources}")
            print(f"  réponse : {r.answer}")
            print(f"  juge : {r.justification}")
    print("=" * 100)


@pytest.fixture(scope="session")
def results() -> list[te.Result]:
    out = [evaluate(q) for q in te.load_questions()]
    print_table(out)
    print_failures(out)
    return out


def test_retrieval(results: list[te.Result]) -> None:
    te._assert_seuil(results, "retrieval")


def test_refus(results: list[te.Result]) -> None:
    te._assert_seuil(results, "refus")


def test_isolation(results: list[te.Result]) -> None:
    te._assert_seuil(results, "isolation")


def test_fidelite(results: list[te.Result]) -> None:
    te._assert_seuil(results, "fidelite")
