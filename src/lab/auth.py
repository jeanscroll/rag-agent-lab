"""Bloc 6, étape 19 : une vraie identité, avec un jeton Microsoft Entra ID vérifié.

Jusqu'ici, l'identité est simulée : l'en-tête X-User-Id est comparé à une table en dur
(USER_GROUPS). N'importe qui peut écrire « X-User-Id: carla ». Ici, l'appelant présente un jeton
d'accès signé par Entra ID ; le serveur vérifie la signature et en déduit les équipes.

Prérequis : docs/AUTH.md, section « Avant de commencer » (inscription de l'API dans Entra ID,
rôles d'application, utilisateurs de test, variables ENTRA_*).

Consignes :
1. Paquet : `uv add "pyjwt[crypto]"` (la signature RS256 a besoin de `cryptography`).
2. _jwks_client() : un seul jwt.PyJWKClient par processus (functools.cache), sur
   JWKS_URL. Il met les clés en cache : ne le recréez pas à chaque requête.
3. verify_token(token) -> Identity :
   - clé de signature : _jwks_client().get_signing_key_from_jwt(token) ;
   - jwt.decode(..., algorithms=["RS256"], audience=settings.entra_audience, issuer=ISSUER,
     options={"require": ["exp", "iat", "aud", "iss"]}). N'acceptez JAMAIS l'algorithme
     choisi par l'en-tête du jeton (attaque « alg: none » ou confusion HS256 / RS256) ;
   - portée : la revendication `scp` (chaîne séparée par des espaces) doit contenir
     settings.entra_scope. Sinon : AuthError ;
   - équipes : la revendication `roles` (rôles d'application). Validez chaque valeur avec
     GROUP_RE : un rôle mal nommé est ignoré et journalisé, jamais inséré dans un filtre ;
   - identifiant stable : `oid` (pas `preferred_username`, qui peut changer, ni `sub`, qui
     dépend de l'application) ;
   - toute erreur PyJWT (jwt.PyJWTError) devient une AuthError, avec un message générique
     pour l'appelant et le détail dans les journaux.
4. Pourquoi des rôles d'application et pas les groupes Entra ? La revendication `groups`
   contient des identifiants (GUID), pas des noms, et elle est remplacée par un simple lien
   au-delà d'un certain nombre de groupes (« overage »). Les rôles portent un nom lisible,
   définis par l'application elle-même. Notez dans docs/AUTH.md ce qu'il faudrait faire
   avec les groupes chez un client qui les impose.

Terminé quand : tests/test_auth.py (à écrire, sans réseau) passe. Fabriquez vos propres jetons
avec une paire de clés RSA générée dans le test (cryptography), et remplacez _jwks_client par
un faux qui renvoie la clé publique. Cas à couvrir : jeton valide ; expiré ; mauvaise
audience ; mauvais émetteur ; portée absente ; signé par une autre clé ; algorithme HS256 ;
rôle au nom invalide (ignoré) ; aucun rôle (identité sans équipe, donc aucun document).

Tests : ISSUER et JWKS_URL sont calculés à l'import à partir de settings. Dans tests/test_auth.py,
monkeypatchez ISSUER (lu à chaque appel) et JWKS_URL, et videz le cache de _jwks_client
(`_jwks_client.cache_clear()`) : ne vérifiez jamais contre un vrai tenant depuis les tests.

Réflexion (entretien) : le jeton dure environ une heure. Un utilisateur retiré d'un rôle à
10 h garde-t-il ses accès jusqu'à 11 h ? Que proposez-vous ?
"""

import logging
import re
from dataclasses import dataclass, field

from lab.config import settings

log = logging.getLogger(__name__)

# Même règle que l'étape 10 : un nom d'équipe ne contient que [a-z0-9_-].
GROUP_RE = re.compile(r"^[a-z0-9_-]+$")

# Jetons v2 : vérifiez que l'API demande bien des jetons v2 (docs/AUTH.md, piège n°1).
ISSUER = f"https://login.microsoftonline.com/{settings.entra_tenant_id}/v2.0"
JWKS_URL = f"https://login.microsoftonline.com/{settings.entra_tenant_id}/discovery/v2.0/keys"


class AuthError(Exception):
    """Jeton absent, invalide, expiré, ou sans la bonne portée."""


@dataclass(frozen=True)
class Identity:
    user_id: str  # revendication oid
    name: str  # pour l'affichage et les journaux, jamais pour les droits
    groups: list[str] = field(default_factory=list)  # équipes, depuis les rôles d'application


def _jwks_client():
    """Client des clés publiques d'Entra ID, unique par processus."""
    raise NotImplementedError("Étape 19, consigne 2")


def verify_token(token: str) -> Identity:
    """Vérifie un jeton d'accès Entra ID et renvoie l'identité ; AuthError sinon."""
    raise NotImplementedError("Étape 19, consigne 3")
