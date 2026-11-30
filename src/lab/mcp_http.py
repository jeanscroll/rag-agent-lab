"""Bloc 6, étape 21 : le serveur MCP en HTTP, protégé par OAuth.

Le serveur du bloc 1 (mcp_server.py) tourne en stdio, sur le poste de l'utilisateur : il n'a
pas besoin d'authentification, et son search_docs prend `team` en argument. Pour un serveur
PARTAGÉ (une équipe entière, un agent dans le cloud), il faut du HTTP, et l'équipe doit venir
de l'identité, jamais d'un argument que le modèle remplit.

mcp_server.py n'est pas modifié : ce fichier est un second serveur, à côté.

Consignes :
1. EntraTokenVerifier(TokenVerifier) : async verify_token(token) -> AccessToken | None.
   Appelez lab.auth.verify_token (étape 19). Jeton invalide : renvoyez None (le SDK répond
   401). Jeton valide : AccessToken(token=token, client_id=<revendication azp ou appid>,
   scopes=<portées>, expires_at=<exp>, subject=identity.user_id,
   claims={"groups": identity.groups, "name": identity.name}).
   Imports : mcp.server.auth.provider (AccessToken, TokenVerifier),
   mcp.server.auth.settings (AuthSettings), pydantic (AnyHttpUrl).
2. Le serveur : FastMCP("rag-agent-lab-http", token_verifier=EntraTokenVerifier(),
   auth=AuthSettings(issuer_url=<émetteur Entra v2>, resource_server_url=MCP_URL,
   required_scopes=[settings.entra_scope]), host=HOST, port=PORT).
   Le SDK publie alors les métadonnées de ressource protégée (RFC 9728) sous
   /.well-known/oauth-protected-resource et répond 401 avec un en-tête WWW-Authenticate
   qui y renvoie. Vérifiez-le avec curl, sans jeton, avant d'écrire le moindre outil.
3. _caller_groups() : get_access_token() (mcp.server.auth.middleware.auth_context) donne le
   jeton vérifié de la requête en cours ; renvoyez ses claims["groups"]. Pas de jeton : [].
4. Outils :
   - search_docs(question: str, k: int = 4) : PAS de paramètre team. Le filtre vient de
     _caller_groups() ; réutilisez la recherche filtrée par groupes de l'étape 10
     (step10_ai_search) ou, avec pgvector, un filtre sur les équipes de l'appelant ;
   - list_teams() : seulement les équipes de l'appelant, pas toutes les équipes de la base
     (lister ce qu'on ne peut pas lire est déjà une fuite d'information).
5. Lancement : `uv run python -m lab.mcp_http` -> mcp.run(transport="streamable-http").
   Point d'accès : MCP_URL (par défaut http://127.0.0.1:8001/mcp ; l'API FastAPI garde le 8000).
6. Client : un jeton dans un en-tête, pour commencer.
   `claude mcp add --transport http rag-lab-http http://127.0.0.1:8001/mcp
    --header "Authorization: Bearer <jeton>"`
   Le jeton s'obtient comme à l'étape 19 (docs/AUTH.md). Il expire : c'est voulu.

Terminé quand :
- sans jeton, ou avec un jeton expiré ou d'une autre audience : 401 ;
- avec le jeton d'alice, search_docs ne renvoie jamais de passage numerique/, même si la
  question le demande, et list_teams ne renvoie que juridique (et les partages) ;
- avec le jeton de carla : juridique et direction ;
- tests/test_mcp_http.py (sans réseau) : appelez les outils en simulant get_access_token
  (monkeypatch) pour alice, carla et un appelant sans jeton.

Réflexion (entretien) :
- Pourquoi ce serveur ne délivre-t-il jamais de jeton lui-même (serveur de ressources,
  et non serveur d'autorisation) ?
- Un client MCP comme Claude Code peut découvrir le serveur d'autorisation tout seul grâce
  aux métadonnées RFC 9728, puis s'enregistrer. Entra ID accepte-t-il l'enregistrement
  dynamique de clients ? Sinon, quelle solution (application cliente préenregistrée,
  passerelle) ? À vérifier dans la documentation, pas de mémoire.
- L'agent ADK (bloc 4) appelle ce serveur pour le compte de l'utilisateur : quel jeton
  transmet-il (on-behalf-of) ? Pourquoi ne pas lui donner un jeton de service tout-puissant ?
"""

import os

from lab.config import settings

HOST = os.getenv("MCP_HTTP_HOST", "127.0.0.1")
PORT = int(os.getenv("MCP_HTTP_PORT", "8001"))
MCP_URL = f"http://{HOST}:{PORT}/mcp"
ISSUER = f"https://login.microsoftonline.com/{settings.entra_tenant_id}/v2.0"


def _caller_groups() -> list[str]:
    """Équipes de l'appelant, lues dans le jeton vérifié de la requête en cours."""
    raise NotImplementedError("Étape 21, consigne 3")


if __name__ == "__main__":
    raise NotImplementedError("Étape 21, consignes 1, 2, 4 et 5")
