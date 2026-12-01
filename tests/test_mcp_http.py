"""Étape 21 : outils du serveur MCP en HTTP, sans réseau.

get_access_token et la recherche sont remplacés : on vérifie que l'équipe vient du jeton de
l'appelant, et que les outils n'acceptent aucun paramètre d'équipe.
"""

import asyncio
import inspect

import pytest
from mcp.server.auth.provider import AccessToken

from lab import auth, mcp_http
from lab.auth import AuthError, Identity


def _token(groups: list[str], subject: str = "oid-x") -> AccessToken:
    return AccessToken(
        token="jeton",
        client_id="client",
        scopes=["access_as_user"],
        subject=subject,
        claims={"groups": groups, "name": "x"},
    )


@pytest.fixture
def search_calls(monkeypatch):
    """Remplace la recherche Azure par un faux qui enregistre ses arguments."""
    calls = []

    def fake_search(question, user_id, k=4, groups=None):
        calls.append({"question": question, "user_id": user_id, "k": k, "groups": groups})
        return [{"source": "juridique/a.pdf", "page": 2, "contenu": "passage juridique"}]

    monkeypatch.setattr(mcp_http.s10, "search", fake_search)
    return calls


def test_search_docs_has_no_team_parameter():
    assert "team" not in inspect.signature(mcp_http.search_docs).parameters


def test_search_docs_uses_caller_groups(monkeypatch, search_calls):
    monkeypatch.setattr(mcp_http, "get_access_token", lambda: _token(["juridique"], "oid-alice"))

    passages = mcp_http.search_docs("cherche dans le rapport du Sénat", k=4)

    assert search_calls[0]["groups"] == ["juridique"]
    assert search_calls[0]["user_id"] == "oid-alice"
    assert passages == [{"n": 1, "source": "juridique/a.pdf", "page": 2, "texte": "passage juridique"}]


def test_search_docs_without_token_returns_nothing(monkeypatch, search_calls):
    monkeypatch.setattr(mcp_http, "get_access_token", lambda: None)

    assert mcp_http.search_docs("question") == []
    assert search_calls == []


def test_search_docs_clamps_k(monkeypatch, search_calls):
    monkeypatch.setattr(mcp_http, "get_access_token", lambda: _token(["juridique"]))

    mcp_http.search_docs("question", k=500)

    assert search_calls[0]["k"] == 10


def test_list_teams_returns_only_caller_teams(monkeypatch):
    monkeypatch.setattr(mcp_http, "get_access_token", lambda: _token(["juridique", "direction"]))

    assert mcp_http.list_teams() == ["direction", "juridique"]


def test_list_teams_without_token_is_empty(monkeypatch):
    monkeypatch.setattr(mcp_http, "get_access_token", lambda: None)

    assert mcp_http.list_teams() == []


def test_verifier_accepts_valid_token(monkeypatch):
    identity = Identity(
        user_id="oid-alice",
        name="Alice",
        groups=["juridique"],
        client_id="client-app",
        expires_at=2_000_000_000,
    )
    monkeypatch.setattr(auth, "verify_token", lambda token: identity)

    access = asyncio.run(mcp_http.EntraTokenVerifier().verify_token("jeton"))

    assert access is not None
    assert access.subject == "oid-alice"
    assert access.client_id == "client-app"
    assert access.expires_at == 2_000_000_000
    assert access.claims == {"groups": ["juridique"], "name": "Alice"}


def test_verifier_refuses_invalid_token(monkeypatch):
    def refuse(token):
        raise AuthError("jeton invalide")

    monkeypatch.setattr(auth, "verify_token", refuse)

    assert asyncio.run(mcp_http.EntraTokenVerifier().verify_token("jeton")) is None


def test_server_is_named_and_exposes_both_tools():
    assert mcp_http.mcp.name == "rag-agent-lab-http"
    tools = asyncio.run(mcp_http.mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {"search_docs", "list_teams"}
