"""Étape 20 : l'API prend l'identité et les équipes du jeton, sans réseau et sans modèle.

Le graphe est remplacé par un faux, qui enregistre ce qu'on lui envoie : on vérifie que les
équipes arrivent depuis le jeton (ou la table, en mode simulated), jamais depuis le corps.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from lab import api, auth
from lab.auth import AuthError, Identity
from lab.config import settings


class FakeGraph:
    def __init__(self, awaiting: bool = False):
        self.awaiting = awaiting
        self.inputs: list[dict] = []
        self.updates: list[dict] = []

    def get_state(self, config):
        interrupts = [object()] if self.awaiting else []
        return SimpleNamespace(values={}, interrupts=interrupts)

    def invoke(self, inputs, config):
        self.inputs.append(inputs)
        return {"messages": [AIMessage("réponse de test")], "citations": []}

    def update_state(self, config, values):
        self.updates.append(values)


@pytest.fixture
def graph(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr(api, "get_graph", lambda: fake)
    monkeypatch.setattr(api, "_config", lambda thread_id: {})
    return fake


@pytest.fixture
def client():
    return TestClient(api.app)


def test_simulated_header_gives_user_and_table_groups(client, graph, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "simulated")

    response = client.post("/ask", json={"question": "bonjour"}, headers={"X-User-Id": "alice"})

    assert response.status_code == 200
    assert graph.inputs[0]["user_id"] == "alice"
    assert graph.inputs[0]["groups"] == ["juridique"]


def test_simulated_unknown_user_refused(client, graph, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "simulated")

    response = client.post("/ask", json={"question": "bonjour"}, headers={"X-User-Id": "mallory"})

    assert response.status_code == 401
    assert graph.inputs == []


def test_entra_without_token_is_401_with_challenge(client, graph, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "entra")

    response = client.post("/ask", json={"question": "bonjour"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert graph.inputs == []


def test_entra_invalid_token_is_401_generic(client, graph, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "entra")

    def refuse(token):
        raise AuthError("détail interne : audience fausse")

    monkeypatch.setattr(auth, "verify_token", refuse)

    response = client.post(
        "/ask", json={"question": "bonjour"}, headers={"Authorization": "Bearer jeton-bidon"}
    )

    assert response.status_code == 401
    # Le détail interne ne sort jamais vers l'appelant.
    assert response.json()["detail"] == "Authentification requise."
    assert graph.inputs == []


def test_entra_teams_come_from_token_not_from_header(client, graph, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "entra")
    monkeypatch.setattr(
        auth,
        "verify_token",
        lambda token: Identity(user_id="oid-alice", name="Alice", groups=["juridique"]),
    )

    # En-tête X-User-Id d'une autre personne : ignoré en mode entra.
    response = client.post(
        "/ask",
        json={"question": "bonjour"},
        headers={"Authorization": "Bearer jeton-valide", "X-User-Id": "carla"},
    )

    assert response.status_code == 200
    assert graph.inputs[0]["user_id"] == "oid-alice"
    assert graph.inputs[0]["groups"] == ["juridique"]


def test_resume_refreshes_groups_from_current_token(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_mode", "entra")
    fake = FakeGraph(awaiting=True)
    monkeypatch.setattr(api, "get_graph", lambda: fake)
    monkeypatch.setattr(api, "_config", lambda thread_id: {})
    # L'owner du thread est lu dans l'état : ici le faux graphe ne connaît pas d'owner.
    monkeypatch.setattr(
        auth,
        "verify_token",
        lambda token: Identity(user_id="oid-alice", name="Alice", groups=["numerique"]),
    )

    response = client.post(
        "/ask/resume",
        json={"thread_id": "t1", "decision": "non"},
        headers={"Authorization": "Bearer jeton-valide"},
    )

    assert response.status_code == 200
    assert fake.updates == [{"groups": ["numerique"]}]
