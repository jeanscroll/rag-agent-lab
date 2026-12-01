"""Étape 19 : vérification des jetons Entra ID, sans réseau.

Les jetons sont fabriqués ici avec une clé RSA de test. Le client JWKS est remplacé par un
faux qui renvoie la clé publique de test : aucun appel à login.microsoftonline.com.
"""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from lab import auth
from lab.config import settings

AUD = "11111111-2222-3333-4444-555555555555"
ISS = "https://login.microsoftonline.com/tenant-de-test/v2.0"


@pytest.fixture
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def config(monkeypatch, signing_key):
    monkeypatch.setattr(settings, "entra_audience", AUD)
    monkeypatch.setattr(settings, "entra_scope", "access_as_user")
    monkeypatch.setattr(auth, "ISSUER", ISS)

    class FakeJWKS:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=signing_key.public_key())

    monkeypatch.setattr(auth, "_jwks_client", lambda: FakeJWKS())


def make_token(key, alg="RS256", **overrides):
    """Jeton signé avec `key`. Une valeur None supprime la revendication."""
    now = int(time.time())
    payload = {
        "aud": AUD,
        "iss": ISS,
        "iat": now,
        "exp": now + 3600,
        "oid": "oid-alice",
        "name": "Alice",
        "scp": "access_as_user",
        "roles": ["juridique"],
    }
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    if alg == "HS256":
        return jwt.encode(payload, "secret-partagé-de-test-de-plus-de-32-octets", algorithm="HS256")
    return jwt.encode(payload, key, algorithm="RS256", headers={"kid": "k1"})


def test_valid_token_gives_identity(signing_key):
    identity = auth.verify_token(make_token(signing_key))

    assert identity.user_id == "oid-alice"
    assert identity.name == "Alice"
    assert identity.groups == ["juridique"]


def test_expired_token_refused(signing_key):
    token = make_token(signing_key, exp=int(time.time()) - 600)
    with pytest.raises(auth.AuthError):
        auth.verify_token(token)


def test_wrong_audience_refused(signing_key):
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(signing_key, aud="autre-application"))


def test_wrong_issuer_refused(signing_key):
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(signing_key, iss="https://evil.example/v2.0"))


def test_missing_scope_refused(signing_key):
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(signing_key, scp="autre_portee"))


def test_signed_by_other_key_refused():
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(other))


def test_hs256_refused(signing_key):
    # Attaque classique : signer avec la clé publique comme secret HMAC. Ici, HS256 est refusé
    # car on n'accepte que RS256.
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(signing_key, alg="HS256"))


def test_invalid_role_name_ignored(signing_key, caplog):
    token = make_token(signing_key, roles=["juridique", "Drop Table; --"])

    identity = auth.verify_token(token)

    assert identity.groups == ["juridique"]
    assert "rôle ignoré" in caplog.text


def test_no_role_gives_identity_without_team(signing_key):
    identity = auth.verify_token(make_token(signing_key, roles=None))

    assert identity.groups == []


def test_missing_oid_refused(signing_key):
    with pytest.raises(auth.AuthError):
        auth.verify_token(make_token(signing_key, oid=None))
