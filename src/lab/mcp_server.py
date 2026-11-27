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

import logging
import sys

import psycopg
from mcp.server.fastmcp import FastMCP

from lab.config import settings
from lab.step2_ingest import get_store

# Logs sur stderr uniquement : stdout est le canal du protocole MCP en stdio.
logging.basicConfig(stream=sys.stderr, level=logging.INFO)
logger = logging.getLogger("rag-agent-lab")

mcp = FastMCP("rag-agent-lab")

MAX_K = 10


def _sql(query: str, params: tuple = ()) -> list[tuple]:
    dsn = settings.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        return conn.execute(query, params).fetchall()


@mcp.tool()
def search_docs(question: str, team: str, k: int = 4) -> list[dict]:
    """Cherche dans les documents internes de l'équipe indiquée.

    Renvoie les passages les plus pertinents, avec leur source (fichier) et leur page,
    pour répondre en citant ses sources. Utilise cet outil pour toute question sur le
    contenu des documents.
    """
    k = max(1, min(k, MAX_K))
    logger.info("search_docs team=%s k=%s", team, k)
    docs = get_store().similarity_search(question, k=k, filter={"team": team})
    return [
        {
            "source": d.metadata["source"],
            "page": d.metadata["page"],
            "extrait": d.page_content[:300],
        }
        for d in docs
    ]


@mcp.tool()
def list_teams() -> list[str]:
    """Liste les équipes qui ont des documents indexés."""
    table = settings.vector_table
    rows = _sql(
        f"SELECT DISTINCT langchain_metadata->>'team' FROM {table} "
        "WHERE langchain_metadata->>'team' IS NOT NULL ORDER BY 1"
    )
    return [r[0] for r in rows]


@mcp.resource("docs://{team}/sources")
def list_sources(team: str) -> str:
    """Fichiers indexés pour une équipe, un par ligne."""
    table = settings.vector_table
    rows = _sql(
        f"SELECT DISTINCT langchain_metadata->>'source' FROM {table} "
        "WHERE langchain_metadata->>'team' = %s ORDER BY 1",
        (team,),
    )
    return "\n".join(r[0] for r in rows) or f"Aucun document indexé pour l'équipe « {team} »."


@mcp.prompt()
def cite_answer(question: str, team: str) -> str:
    """Gabarit : répondre à partir des documents, avec citations."""
    return (
        f"Réponds à la question suivante en français, uniquement à partir des documents de "
        f"l'équipe « {team} ». Utilise l'outil search_docs avec team=« {team} ». Cite chaque "
        f"affirmation avec la source et la page entre crochets, par exemple [juridique/charte.pdf, p. 3]. "
        f"Si les documents ne contiennent pas la réponse, dis : « Je ne trouve pas cette information "
        f"dans les documents ».\n\nQuestion : {question}"
    )


if __name__ == "__main__":
    mcp.run()
