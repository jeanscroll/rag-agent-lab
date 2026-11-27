"""Bloc 1 : votre propre serveur MCP.

Objectif : exposer la recherche documentaire du projet à n'importe quel client MCP
(Claude Code, Claude Desktop, votre agent LangGraph), au lieu d'un outil codé en dur.

Consignes :
1. Créez le serveur : `from mcp.server.fastmcp import FastMCP`, `mcp = FastMCP("rag-agent-lab")`.
2. Outils (@mcp.tool()) — la docstring et les annotations de type sont ce que le client lit :
   - search_docs(question: str, team: str, k: int = 4) -> list[dict]
     réutilise get_store() de l'étape 2, renvoie [{source, page, extrait}] ;
   - list_teams() -> list[str] : équipes présentes dans la base.
3. Ressource (@mcp.resource("docs://{team}/sources")) : liste des fichiers indexés pour une équipe.
4. Prompt (@mcp.prompt()) : un gabarit « réponds avec citations depuis search_docs ».
5. Lancement : `if __name__ == "__main__": mcp.run()` (stdio par défaut).
6. RÈGLE stdio : rien d'autre que le SDK ne doit écrire sur stdout (pas de print ;
   logs vers stderr). Sinon le client reçoit du JSON invalide.

Tester :
- Inspecteur MCP : `uv run mcp dev src/lab/mcp_server.py --with-editable .` (nécessite npx) ;
- Claude Code : `claude mcp add rag-lab -- uv run --directory <chemin absolu du dépôt> python -m lab.mcp_server`,
  puis `/mcp` dans Claude Code et posez une question sur vos documents.

Terminé quand : l'inspecteur liste les 2 outils, la ressource et le prompt ; Claude Code
répond à une question de votre corpus en citant source et page via search_docs.

Réflexion sécurité (entretiens) : ici `team` est encore fourni par l'appelant, comme dans l'API.
Pour un serveur MCP partagé en HTTP, comment l'identité (OAuth) déterminerait-elle l'équipe ?
"""

# TODO : serveur, outils, ressource, prompt
