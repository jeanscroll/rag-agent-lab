"""Bloc 7, étape 24 : plans proposés, validés par un humain, exécutés sans doublon. Sans réseau.

Le modèle est remplacé par un faux qui propose un plan figé. Les actions sont remplacées par des
fausses qui comptent leurs appels : c'est ce compte qui prouve l'idempotence.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from lab import claude_plan as cp
from lab.claude_runtime import RunContext

CTX = RunContext(user_id="alice", groups=["juridique"], run_id="p1")

ETAPES = [
    {
        "outil": "creer_ticket",
        "arguments_json": '{"sujet": "Réclamation 42", "resume": "Retard"}',
        "raison": "tracer",
    },
    {
        "outil": "envoyer_message",
        "arguments_json": '{"destinataire": "demandeur", "texte": "Pris en charge"}',
        "raison": "prévenir",
    },
    {
        "outil": "envoyer_message",
        "arguments_json": '{"destinataire": "support", "texte": "Relance"}',
        "raison": "suivre",
    },
]


class FakeClient:
    """Renvoie un plan figé, sous la forme d'un appel à l'outil proposer_plan."""

    def __init__(self, etapes):
        block = SimpleNamespace(
            type="tool_use", id="p", name="proposer_plan", input={"etapes": etapes}
        )
        self.messages = SimpleNamespace(
            create=lambda **kwargs: SimpleNamespace(content=[block])
        )


@pytest.fixture
def plans_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cp, "PLANS_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def appels(monkeypatch):
    """Remplace les actions par des fausses qui comptent leurs appels (signatures inchangées)."""
    compteur = {"creer_ticket": [], "envoyer_message": []}

    def ticket(sujet, resume):
        compteur["creer_ticket"].append(sujet)
        return "TCK-1"

    def message(destinataire, texte):
        compteur["envoyer_message"].append(destinataire)
        return "MSG-1"

    monkeypatch.setitem(cp.ACTIONS, "creer_ticket", ticket)
    monkeypatch.setitem(cp.ACTIONS, "envoyer_message", message)
    return compteur


def proposer(etapes=ETAPES, urgency="normal"):
    return cp.propose_plan(
        "Escalade la réclamation",
        CTX,
        "modele-de-test",
        urgency=urgency,
        client=FakeClient(etapes),
    )


def statuts(plan_id):
    plan = cp._load(plan_id)
    return plan["status"], [e["statut"] for e in plan["steps"]]


def test_double_validation_n_execute_qu_une_fois(plans_dir, appels):
    plan_id = proposer()

    assert cp.validate(plan_id, "Dan") == "plan validé par Dan"
    assert cp.validate(plan_id, "Erin") == "déjà validé par Dan"
    assert cp.execute(plan_id) == "executee"
    assert cp.execute(plan_id) == "executee"  # second passage : rien ne se rejoue

    assert len(appels["creer_ticket"]) == 1
    assert len(appels["envoyer_message"]) == 2


def test_panne_a_l_etape_2_laisse_les_suivantes_en_attente(
    plans_dir, appels, monkeypatch
):
    def panne(destinataire, texte):
        raise ConnectionError("messagerie indisponible")

    monkeypatch.setitem(cp.ACTIONS, "envoyer_message", panne)
    plan_id = proposer()
    cp.validate(plan_id, "Dan")

    assert cp.execute(plan_id) == "partiel"

    status, steps = statuts(plan_id)
    assert status == "partiel"
    assert steps == ["executee", "echouee", "en_attente"]
    assert len(appels["creer_ticket"]) == 1


def test_resume_ne_rejoue_pas_l_etape_1(plans_dir, appels, monkeypatch):
    echec = {"actif": True}

    def message(destinataire, texte):
        if echec["actif"]:
            raise ConnectionError("messagerie indisponible")
        appels["envoyer_message"].append(destinataire)
        return "MSG-1"

    monkeypatch.setitem(cp.ACTIONS, "envoyer_message", message)
    plan_id = proposer()
    cp.validate(plan_id, "Dan")
    cp.execute(plan_id)

    echec["actif"] = False
    assert cp.resume(plan_id) == "executee"

    assert len(appels["creer_ticket"]) == 1  # l'étape 1 n'a pas été rejouée
    assert statuts(plan_id) == ("executee", ["executee", "executee", "executee"])


def test_plan_expire_est_refuse(plans_dir, appels, monkeypatch):
    plan_id = proposer(urgency="normal")
    apres_expiration = datetime.now(UTC) + timedelta(hours=25)
    monkeypatch.setattr(cp, "_now", lambda: apres_expiration)

    assert cp.validate(plan_id, "Dan") == "plan expiré : validation refusée"
    assert cp.execute(plan_id) == "plan expiré : exécution refusée"
    assert appels == {"creer_ticket": [], "envoyer_message": []}


def test_etape_retiree_par_le_valideur_n_est_jamais_executee(plans_dir, appels):
    plan_id = proposer()

    assert (
        cp.validate(plan_id, "Dan", remove_steps=[3]) == "plan validé par Dan (modifié)"
    )
    assert cp.execute(plan_id) == "executee"

    _, steps = statuts(plan_id)
    assert steps == ["executee", "executee", "retiree"]
    assert len(appels["envoyer_message"]) == 1  # seule la deuxième étape a été envoyée


def test_proposition_avec_outil_inconnu_est_refusee(plans_dir):
    etapes = [{"outil": "supprimer_base", "arguments_json": "{}", "raison": "non"}]

    with pytest.raises(ValueError, match="outil inconnu"):
        proposer(etapes)


def test_arguments_qui_ne_collent_pas_sont_refuses(plans_dir):
    etapes = [
        {
            "outil": "creer_ticket",
            "arguments_json": '{"sujet": "x", "team": "numerique"}',
            "raison": "x",
        }
    ]

    with pytest.raises(TypeError):
        proposer(etapes)


class ArretBrutal(BaseException):
    """Simule la mort du processus : non attrapée par le `except Exception` de execute()."""


def interrompre_a_l_etape_2(monkeypatch):
    def meurt(destinataire, texte):
        raise ArretBrutal

    with monkeypatch.context() as m:
        m.setitem(cp.ACTIONS, "envoyer_message", meurt)
        plan_id = proposer()
        cp.validate(plan_id, "Dan")
        with pytest.raises(ArretBrutal):
            cp.execute(plan_id)
    return plan_id


def test_plan_interrompu_demande_une_verification_sans_rien_rejouer(
    plans_dir, appels, monkeypatch
):
    plan_id = interrompre_a_l_etape_2(monkeypatch)

    assert cp.execute(plan_id) == "plan en_cours : rien à exécuter"
    assert cp.resume(plan_id).startswith("étape à vérifier")

    assert statuts(plan_id) == ("partiel", ["executee", "a_verifier", "en_attente"])
    assert len(appels["creer_ticket"]) == 1
    assert appels["envoyer_message"] == []


@pytest.mark.parametrize(
    ("done", "envois"), [(True, ["support"]), (False, ["demandeur", "support"])]
)
def test_plan_interrompu_reprend_apres_confirmation(
    plans_dir, appels, monkeypatch, done, envois
):
    plan_id = interrompre_a_l_etape_2(monkeypatch)
    cp.resume(plan_id)

    cp.confirm(plan_id, 2, done=done, verifier="Erin")
    assert cp.resume(plan_id) == "executee"

    assert len(appels["creer_ticket"]) == 1
    assert appels["envoyer_message"] == envois


def test_confirmation_refusee_hors_etape_a_verifier(plans_dir, appels):
    plan_id = proposer()
    cp.validate(plan_id, "Dan")

    assert cp.confirm(plan_id, 1, done=True, verifier="Erin") == (
        "rien à confirmer pour cette étape"
    )
    assert statuts(plan_id) == ("validee", ["en_attente"] * 3)
