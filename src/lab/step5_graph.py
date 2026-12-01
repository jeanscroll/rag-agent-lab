"""Étape 5 (jour 2) : le même agent en LangGraph.

Objectif : remplacer la boucle « maison » de l'étape 4 par un graphe à état,
avec mémoire de conversation et validation humaine.

Consignes :
1. Définissez l'état (TypedDict) : messages (avec le reducer add_messages), team.
2. Nœuds : "agent" (appelle le modèle avec les outils liés) et "tools" (ToolNode).
   Transition conditionnelle : si le dernier message contient des appels d'outils
   -> "tools", sinon -> END. Puis "tools" -> "agent".
3. Mémoire : compilez avec un checkpointer (InMemorySaver pour commencer) et passez
   config={"configurable": {"thread_id": "..."}} : vérifiez que l'agent se souvient
   de la question précédente dans le même thread, et pas dans un autre.
4. Validation humaine : avant d'exécuter escalate_to_human, utilisez interrupt()
   pour demander confirmation, puis reprenez avec Command(resume=...).
5. Gardez le CallbackHandler Langfuse : comparez la trace avec celle de l'étape 4.

Terminé quand : mémoire par thread OK, l'escalade attend une confirmation puis reprend.
Bonus : remplacez InMemorySaver par un checkpointer Postgres (même base).
Bonus 2 : un superviseur qui route vers 2 agents spécialisés (un par équipe).

Écart volontaire avec la consigne 2 : le nœud "tools" est écrit à la main (pas ToolNode),
pour deux raisons. L'équipe vient de l'état et non du modèle, comme à l'étape 4. Et
l'interrupt doit être la première instruction du nœud : à la reprise, LangGraph rejoue
tout le nœud, donc rien ne doit avoir été exécuté avant la confirmation.

Lancer : uv run python -m lab.step5_graph
"""

from typing import Annotated, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt

from lab.step4_tools import SYSTEM_PROMPT, build_agent, execute_tool

APPROBATIONS = {"oui", "yes", "ok", "true"}


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    user_id: str  # utilisateur authentifié : détermine les droits de recherche
    # Équipes de l'utilisateur, depuis son jeton vérifié (étape 20). Rafraîchies à chaque requête.
    groups: list[str]
    # Citations des recherches du dernier passage dans "tools" (remplacées à chaque fois).
    citations: list[dict]


def agent_node(state: AgentState, config: RunnableConfig) -> dict:
    model = build_agent()
    response = model.invoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]], config)
    return {"messages": [response]}


def tools_node(state: AgentState, config: RunnableConfig) -> dict:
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
    citations: list[dict] = []
    for call in calls:
        if call["name"] == "escalate_to_human" and not approved:
            messages.append(
                ToolMessage(
                    content="Escalade refusée par l'opérateur : aucun ticket créé.",
                    tool_call_id=call["id"],
                )
            )
            continue
        tool_message = execute_tool(call, state["user_id"], config, groups=state.get("groups"))
        messages.append(tool_message)
        citations.extend(tool_message.artifact or [])
    return {"messages": messages, "citations": citations}


def route_after_agent(state: AgentState) -> str:
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else END


def build_graph():
    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tools_node)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=InMemorySaver())


def _config(thread_id: str) -> dict:
    return {
        "configurable": {"thread_id": thread_id},
        "callbacks": [CallbackHandler()],
    }


def ask(graph, question: str, thread_id: str, user_id: str = "alice") -> dict:
    """Envoie une question dans un thread. Le thread garde l'historique entre les appels."""
    return graph.invoke({"messages": [HumanMessage(question)], "user_id": user_id}, _config(thread_id))


def resume(graph, thread_id: str, value: str) -> dict:
    """Reprend un thread en pause (interrupt) avec la réponse humaine."""
    return graph.invoke(Command(resume=value), _config(thread_id))


def last_text(result: dict) -> str:
    return result["messages"][-1].content


def main() -> None:
    graph = build_graph()
    get_client()  # initialise le client Langfuse avant les appels
    checks = []

    # 1. Mémoire par thread : le même thread se souvient, un autre thread non.
    ask(graph, "Retiens ceci : mon projet s'appelle Alpha.", "memoire-A")
    souvient = "alpha" in last_text(ask(graph, "Comment s'appelle mon projet ?", "memoire-A")).lower()
    checks.append(("mémoire dans le même thread", souvient))

    oublie = "alpha" not in last_text(ask(graph, "Comment s'appelle mon projet ?", "memoire-B")).lower()
    checks.append(("pas de mémoire dans un autre thread", oublie))

    # 2. Validation humaine : l'escalade s'arrête, attend une réponse, puis reprend.
    question_esc = "Je veux signaler une fuite de données clients : peux-tu transmettre à un humain ?"

    ask(graph, question_esc, "escalade-oui")
    en_pause = len(graph.get_state(_config("escalade-oui")).interrupts) > 0
    checks.append(("escalade en pause, en attente de confirmation", en_pause))
    result = resume(graph, "escalade-oui", "oui")
    ticket = any(
        isinstance(m, ToolMessage) and m.content == "ticket créé" for m in result["messages"]
    )
    checks.append(("après « oui » : ticket créé", ticket))

    ask(graph, question_esc, "escalade-non")
    resume(graph, "escalade-non", "non")
    state = graph.get_state(_config("escalade-non")).values
    refus = any(
        isinstance(m, ToolMessage) and "refusée" in m.content for m in state["messages"]
    )
    checks.append(("après « non » : escalade refusée, aucun ticket", refus))

    for label, ok in checks:
        print(f"{'OK    ' if ok else 'ÉCHEC'} {label}")
    get_client().flush()  # envoie les traces avant la fin du script


if __name__ == "__main__":
    main()
