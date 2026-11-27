"""Bloc 1, suite : l'agent LangGraph consomme VOTRE serveur MCP.

Objectif : remplacer l'outil Python search_docs de l'étape 5 par l'outil exposé en MCP.
C'est l'architecture réelle des plateformes d'agents : les outils vivent dans des serveurs
MCP, les agents les découvrent.

Consignes :
1. `from langchain_mcp_adapters.client import MultiServerMCPClient`.
2. Configurez le client avec votre serveur en stdio :
   {"rag-lab": {"command": "uv", "args": ["run", "python", "-m", "lab.mcp_server"], "transport": "stdio"}}
3. `tools = await client.get_tools()` (API asynchrone : utilisez asyncio.run dans main).
4. Reconstruisez le graphe de l'étape 5 avec ces outils (ToolNode(tools), model.bind_tools(tools)) ;
   gardez escalate_to_human en outil local (avec son interrupt).
5. Langfuse : comparez une trace de l'étape 5 et une trace de l'étape 8.
   Où apparaît l'appel MCP ? Combien de latence ajoute-t-il ?

Terminé quand : les questions de eval/questions.jsonl passent par l'outil MCP et
`uv run pytest` reste au-dessus des seuils (branchez build_rag_chain ou le graphe
de l'étape 8 dans le test, au choix).
"""


async def build_graph():
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
