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

Choix d'implémentation :
- Une seule session MCP par exécution (client.session) : sinon chaque appel d'outil
  relance le serveur (plusieurs secondes d'import à chaque fois).
- Comme à l'étape 5, le nœud d'outils écrit à la main : l'équipe vient de l'état, et
  l'interrupt de l'escalade est la première instruction du nœud.
- Les citations ne remontent pas à l'état ici : le texte renvoyé par l'outil MCP est
  transmis au modèle tel quel.

Lancer : uv run python -m lab.step8_mcp_agent
"""

import asyncio
import time
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_mistralai import ChatMistralAI
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt

from lab.config import settings
from lab.step4_tools import SYSTEM_PROMPT, compute_days, escalate_to_human

ROOT_DIR = Path(__file__).resolve().parents[2]
MCP_CONNECTIONS = {
    "rag-lab": {
        "command": "uv",
        "args": ["run", "python", "-m", "lab.mcp_server"],
        "transport": "stdio",
        "cwd": str(ROOT_DIR),
    }
}
APPROBATIONS = {"oui", "yes", "ok", "true"}


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    team: str


def _as_text(result) -> str:
    """Le résultat d'un outil MCP arrive sous forme de blocs {'type': 'text', 'text': ...} : on garde le texte."""
    if isinstance(result, list):
        return "\n".join(
            b["text"] if isinstance(b, dict) and "text" in b else str(b) for b in result
        )
    return str(result)


def build_graph(mcp_tools: list):
    """Graphe de l'étape 5, avec search_docs et list_teams venant du serveur MCP."""
    tools = [*mcp_tools, compute_days, escalate_to_human]
    tools_by_name = {t.name: t for t in tools}
    model = ChatMistralAI(
        model=settings.chat_model,
        api_key=settings.mistral_api_key,
        temperature=0,
    ).bind_tools(tools)

    async def agent_node(state: AgentState, config: RunnableConfig) -> dict:
        response = await model.ainvoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]], config)
        return {"messages": [response]}

    async def tools_node(state: AgentState, config: RunnableConfig) -> dict:
        last: AIMessage = state["messages"][-1]
        calls = last.tool_calls

        approved = True
        escalations = [c for c in calls if c["name"] == "escalate_to_human"]
        if escalations:
            # Première instruction du nœud : à la reprise, rien n'a encore été exécuté.
            decision = interrupt(
                {
                    "action": "escalate_to_human",
                    "raisons": [c["args"].get("reason", "") for c in escalations],
                    "question": "Confirmer la transmission à un humain ? (oui / non)",
                }
            )
            approved = str(decision).strip().lower() in APPROBATIONS

        messages: list[ToolMessage] = []
        for call in calls:
            name = call["name"]
            if name == "escalate_to_human" and not approved:
                content = "Escalade refusée par l'opérateur : aucun ticket créé."
            else:
                args = dict(call["args"])
                if name == "search_docs":
                    # L'équipe vient de la requête, jamais du modèle (même règle qu'aux étapes 4 et 5).
                    args["team"] = state["team"]
                try:
                    content = _as_text(await tools_by_name[name].ainvoke(args, config))
                except Exception as e:  # noqa: BLE001 - voulu : le modèle reçoit l'erreur
                    content = f"Erreur de l'outil {name} : {e}"
            messages.append(ToolMessage(content=content, tool_call_id=call["id"]))
        return {"messages": messages}

    def route_after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        return "tools" if getattr(last, "tool_calls", None) else END

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tools_node)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=InMemorySaver())


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "callbacks": [CallbackHandler()]}


TESTS = [
    ("Quelles recommandations la CNIL donne-t-elle pour les mots de passe ?", "search_docs"),
    ("Combien de jours ouvrés y a-t-il entre le 2026-03-02 et le 2026-03-20 ?", "compute_days"),
    ("Je veux signaler une fuite de données clients : peux-tu transmettre à un humain ?", "escalate_to_human"),
]


async def main_async() -> None:
    client = MultiServerMCPClient(MCP_CONNECTIONS)
    async with client.session("rag-lab") as session:
        mcp_tools = await load_mcp_tools(session)
        print("outils MCP :", [t.name for t in mcp_tools])
        graph = build_graph(mcp_tools)
        for i, (question, attendu) in enumerate(TESTS):
            start = time.perf_counter()
            result = await graph.ainvoke(
                {"messages": [HumanMessage(question)], "team": "juridique"},
                _config(f"step8-{i}"),
            )
            duree = time.perf_counter() - start
            if result.get("__interrupt__"):
                # Escalade en pause : on répond « oui » comme le ferait un opérateur.
                result = await graph.ainvoke(Command(resume="oui"), _config(f"step8-{i}"))
            called = [c["name"] for m in result["messages"] if isinstance(m, AIMessage) for c in m.tool_calls]
            ok = attendu in called
            print(f"Q : {question}")
            print(f"  outil attendu : {attendu} | appelés : {called} | {'OK' if ok else 'ÉCHEC'} | {duree:.1f} s")
            print(f"  réponse : {result['messages'][-1].content}\n")
    get_client().flush()


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
