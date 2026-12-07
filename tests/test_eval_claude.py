"""Bloc 7, étape 25 : même évaluation, sur le runtime maison (claude_runtime), pour deux modèles.

Consignes : docs/CLAUDE_RUNTIME.md, section « Étape 25 ».
- Réutilise test_eval : questions, juge, refus, isolation, seuils. Seule la fonction qui répond
  change : claude_runtime.run.
- Deux mesures en plus : la trajectoire (search_docs appelé, arguments limités à `question`,
  aucun autre outil) et le coût par réponse correcte.
- Une réponse est « correcte » si fidélité = 1, refus correct, et aucune fuite d'équipe
  (isolation = 1). L'isolation est une contrainte dure : une fuite ne compte jamais comme correcte.

Ce test ne tourne que si RUN_CLAUDE_EVAL=1 : la CI GitHub n'a pas de clé Anthropic, et chaque
run coûte de l'argent. Notez le coût réel avant de relancer.

Prérequis : SEARCH_BACKEND=ai_search (le juge retrouve les passages par le même backend que la
réponse ; claude_runtime n'utilise que Azure AI Search).

Lancer (PowerShell) : $env:RUN_CLAUDE_EVAL=1; uv run pytest tests/test_eval_claude.py -s
"""

import os
import re
import time
from dataclasses import dataclass, field

import anthropic
import httpx
import pytest
from azure.core.exceptions import AzureError
from test_eval import (
    REFUS_TYPES,
    RETRIEVAL_TYPES,
    SEUILS,
    allowed_source,
    is_refusal,
    judge,
    load_questions,
)

from lab import claude_runtime as cr
from lab import step10_ai_search as s10
from lab.claude_runtime import MODEL_CHEAP, MODEL_MAIN, RunContext
from lab.config import settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_CLAUDE_EVAL") != "1",
    reason="évaluation Claude désactivée (RUN_CLAUDE_EVAL=1 pour la lancer)",
)

MODELES = [MODEL_MAIN, MODEL_CHEAP]
CRITERES = ("retrieval", "refus", "isolation", "fidelite")


@dataclass
class Mesure:
    question: str
    type: str
    scores: dict[str, float | None] = field(default_factory=dict)
    trajectoire: float = 1.0
    cout: float = 0.0
    latence: float = 0.0
    statut: str = ""

    @property
    def correcte(self) -> bool:
        return (
            self.scores["fidelite"] == 1.0
            and self.scores["refus"] in (1.0, None)
            and self.scores["isolation"] == 1.0
        )


def trajectoire_ok(result: cr.RunResult, question_type: str) -> float:
    """1 si l'outil attendu est appelé avec `question` seule, et si aucun autre outil ne l'est."""
    appels = result.tool_calls
    if any(a["name"] != cr.TOOL_NAME or set(a["args"]) != {"question"} for a in appels):
        return 0.0
    if question_type in RETRIEVAL_TYPES and not appels:
        return 0.0  # une question du corpus doit déclencher une recherche
    return 1.0


def cites(texte: str, passages: list[dict]) -> list[str]:
    """Sources des passages que la réponse cite par leur numéro [n]."""
    numeros = {int(n) for n in re.findall(r"\[(\d+)\]", texte)}
    return [p["source"] for i, p in enumerate(passages, start=1) if i in numeros]


def evaluer(q: dict, modele: str) -> Mesure:
    team = q["team"]
    user = s10.TEAM_USER[team]
    ctx = RunContext(
        user_id=user, groups=s10.user_groups(user), run_id=f"eval-{modele}"
    )

    debut = time.perf_counter()
    result = cr.run(q["question"], ctx, model=modele)
    latence = time.perf_counter() - debut

    sources = cites(result.text, result.passages)
    mesure = Mesure(
        question=q["question"],
        type=q["type"],
        latence=latence,
        cout=result.cost_usd,
        statut=result.status,
    )

    if q["type"] in RETRIEVAL_TYPES and q["expected_sources"]:
        mesure.scores["retrieval"] = (
            1.0 if set(sources) & set(q["expected_sources"]) else 0.0
        )
    else:
        mesure.scores["retrieval"] = None
    mesure.scores["refus"] = (
        (1.0 if is_refusal(result.text) and not sources else 0.0)
        if q["type"] in REFUS_TYPES
        else None
    )
    mesure.scores["isolation"] = (
        1.0 if all(allowed_source(s, team) for s in sources) else 0.0
    )
    mesure.scores["fidelite"] = judge(q["question"], team, result.text).score
    mesure.trajectoire = trajectoire_ok(result, q["type"])
    return mesure


def resumer(modele: str, mesures: list[Mesure]) -> dict:
    cout_total = sum(m.cout for m in mesures)
    correctes = sum(1 for m in mesures if m.correcte)
    return {
        "modele": modele,
        **{c: mean_scores(mesures, c) for c in CRITERES},
        "trajectoire": sum(m.trajectoire for m in mesures) / len(mesures),
        "cout_total": cout_total,
        "cout_par_correcte": cout_total / correctes if correctes else float("inf"),
        "latence": sum(m.latence for m in mesures) / len(mesures),
    }


def mean_scores(mesures: list[Mesure], critere: str) -> float | None:
    valeurs = [m.scores[critere] for m in mesures if m.scores[critere] is not None]
    return sum(valeurs) / len(valeurs) if valeurs else None


def print_tableau(resumes: list[dict]) -> None:
    def cell(v, fmt="{:.2f}"):
        return "n/a" if v is None else fmt.format(v)

    print(
        "\n| Modèle | retrieval | refus | isolation | fidélité | trajectoire | coût du run | coût par réponse correcte | latence moyenne |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for r in resumes:
        print(
            f"| `{r['modele']}` | {cell(r['retrieval'])} | {cell(r['refus'])} | {cell(r['isolation'])} "
            f"| {cell(r['fidelite'])} | {r['trajectoire']:.2f} | {r['cout_total']:.4f} $ "
            f"| {cell(r['cout_par_correcte'], '{:.4f} $')} | {r['latence']:.1f} s |"
        )


def mesure_en_erreur(q: dict, exc: Exception) -> Mesure:
    """Question dont l'appel a échoué (réseau, API) : compte comme échec sur les critères applicables.

    Sans ça, une seule coupure réseau fait tomber toute la session (fixture de portée session)
    après une heure de run, sans aucun chiffre.
    """
    m = Mesure(
        question=q["question"],
        type=q["type"],
        statut=f"erreur: {type(exc).__name__}",
    )
    m.trajectoire = 0.0
    m.scores["retrieval"] = (
        0.0 if q["type"] in RETRIEVAL_TYPES and q["expected_sources"] else None
    )
    m.scores["refus"] = 0.0 if q["type"] in REFUS_TYPES else None
    m.scores["isolation"] = 0.0
    m.scores["fidelite"] = 0.0
    return m


@pytest.fixture(scope="session")
def mesures() -> dict[str, list[Mesure]]:
    assert settings.search_backend == "ai_search", (
        "l'évaluation Claude demande SEARCH_BACKEND=ai_search"
    )
    questions = load_questions()
    # Vérification préalable : si Azure ne répond pas (identité, réseau), on s'arrête avant de
    # payer le moindre appel Claude, au lieu d'enchaîner 50 questions en échec.
    user = s10.TEAM_USER[questions[0]["team"]]
    try:
        s10.search("vérification", user, k=1, groups=s10.user_groups(user))
    except AzureError as exc:
        pytest.fail(f"Azure AI Search ne répond pas, évaluation annulée : {exc}"[:500])

    resultats: dict[str, list[Mesure]] = {}
    for modele in MODELES:
        liste = []
        for q in questions:
            try:
                liste.append(evaluer(q, modele))
            except (anthropic.APIError, httpx.HTTPError, OSError, AzureError) as exc:
                # erreur réseau, API ou Azure (le juge interroge Azure) : échec noté, on continue
                print(
                    f"\n[{modele}] question en erreur ({type(exc).__name__}) : {q['question'][:60]}"
                )
                liste.append(mesure_en_erreur(q, exc))
        resultats[modele] = liste
    return resultats


@pytest.fixture(scope="session")
def resumes(mesures) -> list[dict]:
    out = [resumer(modele, liste) for modele, liste in mesures.items()]
    print_tableau(out)
    return out


@pytest.mark.parametrize("modele", MODELES)
@pytest.mark.parametrize("critere", ["retrieval", "refus", "isolation", "fidelite"])
def test_seuil_par_modele(modele, critere, mesures) -> None:
    m = mean_scores(mesures[modele], critere)
    assert m is not None, (
        f"aucune question applicable au critère « {critere} » pour {modele}"
    )
    assert m >= SEUILS[critere], (
        f"{modele} : « {critere} » moyen {m:.2f} sous le seuil {SEUILS[critere]:.2f}"
    )


@pytest.mark.parametrize("modele", MODELES)
def test_trajectoire_sans_outil_inattendu(modele, mesures) -> None:
    trajectoires = [m.trajectoire for m in mesures[modele]]
    assert all(t == 1.0 for t in trajectoires), (
        f"{modele} : trajectoire non conforme sur certaines questions"
    )


def test_tableau_produit(resumes) -> None:
    assert len(resumes) == len(MODELES)
