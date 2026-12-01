"""Étape 4 : outils et traces Langfuse.

Objectif : laisser le modèle choisir entre plusieurs outils, et tout tracer.

Consignes :
1. Déclarez 3 outils avec le décorateur @tool (docstring claire : c'est elle que le modèle lit) :
   - search_docs(question, team) : réutilise la chaîne de l'étape 3 ;
   - compute_days(start, end) : nombre de jours ouvrés entre deux dates ;
   - escalate_to_human(reason) : retourne simplement « ticket créé » (simulation).
2. Liez les outils au modèle : model.bind_tools([...]). Exécutez l'outil choisi
   et renvoyez son résultat au modèle (boucle simple, 3 tours maximum).
3. Langfuse : `from langfuse.langchain import CallbackHandler`, puis passez
   config={"callbacks": [CallbackHandler()]} à chaque invoke. Les clés sont lues
   depuis .env (LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL).
4. Testez 3 questions qui doivent déclencher chacun des 3 outils.

Équivalent Langflow : bloc Agent avec plusieurs Tools.
Terminé quand : bon outil choisi 3 fois sur 3, traces visibles dans Langfuse
(durée, coût, entrées / sorties de chaque outil).

Lancer : uv run python -m lab.step4_tools
"""

from contextvars import ContextVar
from datetime import date, timedelta

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langfuse import get_client, observe
from langfuse.langchain import CallbackHandler
from pydantic import BaseModel

from lab import step10_ai_search as s10
from lab.config import get_chat_model

MAX_TOURS = 3


# Utilisateur de la requête en cours : fixé par le code (jamais par le modèle).
CURRENT_USER: ContextVar[str] = ContextVar("current_user")
# Équipes de l'utilisateur, depuis le jeton vérifié (étape 20). None : repli sur la table.
CURRENT_GROUPS: ContextVar[list[str] | None] = ContextVar("current_groups", default=None)


@tool(response_format="content_and_artifact")
def search_docs(question: str) -> tuple[str, list[dict]]:
    """Cherche la réponse dans les documents auxquels l'utilisateur a accès.

    Utilise cet outil pour toute question sur le contenu des documents
    (recommandations de la CNIL, IA dans les administrations, missions, etc.).
    Renvoie la réponse et ses sources.
    """
    answer = s10.answer_for_user(question, CURRENT_USER.get(), groups=CURRENT_GROUPS.get())
    sources = "; ".join(f"{c.source}, p. {c.page}" for c in answer.citations) or "aucune"
    # Le texte va au modèle ; les citations (artifact) vont au code, pas au modèle.
    content = f"{answer.reponse}\nSources : {sources}"
    return content, [c.model_dump() for c in answer.citations]


@tool
def compute_days(start: str, end: str) -> str:
    """Calcule le nombre de jours ouvrés (lundi à vendredi) entre deux dates.

    Dates au format AAAA-MM-JJ. La date de début est exclue, la date de fin incluse.
    Les jours fériés ne sont pas pris en compte.
    Utilise cet outil pour toute question de délai ou de durée en jours ouvrés.
    """
    d0 = date.fromisoformat(start)
    d1 = date.fromisoformat(end)
    if d1 < d0:
        raise ValueError("la date de fin est antérieure à la date de début")
    jours = [d0 + timedelta(days=i) for i in range(1, (d1 - d0).days + 1)]
    return str(sum(1 for j in jours if j.weekday() < 5))


@tool
def escalate_to_human(reason: str) -> str:
    """Transmet la demande à un agent humain (simulation : crée un ticket).

    Utilise cet outil quand la demande est sensible, qu'elle est une réclamation,
    ou qu'elle ne peut pas être traitée automatiquement.
    """
    return "ticket créé"


TOOLS = [search_docs, compute_days, escalate_to_human]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}

SYSTEM_PROMPT = (
    "Tu es un assistant interne, tu réponds en français. "
    "Tu as accès à l'historique de cette conversation : si l'utilisateur t'a donné "
    "une information plus tôt (un nom, un projet, une préférence), utilise-la pour répondre. "
    "Pour toute question sur le contenu des documents, utilise search_docs, et ne réponds "
    "jamais sur ce contenu sans lui. "
    "Utilise compute_days pour compter des jours ouvrés, et escalate_to_human pour "
    "transmettre une demande à un humain. "
    "N'annonce aucune action (ticket, envoi, délai) que tu n'as pas réellement effectuée "
    "par un outil. Si un outil renvoie une erreur, dis-le simplement."
)


class AgentResult(BaseModel):
    answer: str
    tool_calls: list[str]
    trace_id: str | None = None


def build_agent():
    """Le modèle, avec les 3 outils liés (il peut répondre ou appeler un outil)."""
    return get_chat_model().bind_tools(TOOLS)


def execute_tool(
    call: dict, user_id: str, config: dict, groups: list[str] | None = None
) -> ToolMessage:
    """Exécute un appel d'outil demandé par le modèle et renvoie son ToolMessage.

    L'utilisateur vient de la requête, jamais du modèle : il est posé dans CURRENT_USER
    pendant l'appel, et les arguments du modèle sont limités à ceux de l'outil.
    L'erreur d'un outil est renvoyée au modèle, qui peut corriger son appel.
    """
    name = call["name"]
    args = dict(call["args"])
    if name == "search_docs":
        args = {"question": str(args.get("question", ""))}
    token = CURRENT_USER.set(user_id)
    groups_token = CURRENT_GROUPS.set(groups)
    try:
        # Invoquer avec un ToolCall renvoie un ToolMessage, avec son artifact éventuel.
        tool_call = {"name": name, "args": args, "id": call["id"], "type": "tool_call"}
        return TOOLS_BY_NAME[name].invoke(tool_call, config=config)
    except Exception as e:  # noqa: BLE001 - voulu : le modèle reçoit l'erreur et peut corriger son appel
        return ToolMessage(content=f"Erreur de l'outil {name} : {e}", tool_call_id=call["id"])
    finally:
        CURRENT_GROUPS.reset(groups_token)
        CURRENT_USER.reset(token)


@observe(name="agent_run")
def run_agent(agent, question: str, team: str) -> AgentResult:
    """Une question = une trace Langfuse, avec tous les appels du modèle et des outils dedans."""
    handler = CallbackHandler()
    config = {"callbacks": [handler]}

    messages: list[BaseMessage] = [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)]
    called: list[str] = []

    for _ in range(MAX_TOURS):
        ai: AIMessage = agent.invoke(messages, config=config)
        messages.append(ai)
        if not ai.tool_calls:
            return AgentResult(
                answer=ai.content,
                tool_calls=called,
                trace_id=get_client().get_current_trace_id(),
            )
        for call in ai.tool_calls:
            called.append(call["name"])
            messages.append(execute_tool(call, s10.TEAM_USER[team], config))

    return AgentResult(
        answer=f"(arrêt : {MAX_TOURS} tours atteints sans réponse finale)",
        tool_calls=called,
        trace_id=get_client().get_current_trace_id(),
    )


# (question, outil attendu) : une question par outil, comme demandé par la consigne.
TESTS = [
    ("Quelles recommandations la CNIL donne-t-elle pour les mots de passe ?", "search_docs"),
    # Lundi 2026-03-02 -> vendredi 2026-03-20 : 14 jours ouvrés attendus.
    ("Combien de jours ouvrés y a-t-il entre le 2026-03-02 et le 2026-03-20 ?", "compute_days"),
    ("Je veux signaler une fuite de données clients : peux-tu transmettre à un humain ?", "escalate_to_human"),
]


def main() -> None:
    agent = build_agent()
    get_client()  # initialise le client Langfuse avant les appels
    for question, attendu in TESTS:
        result = run_agent(agent, question, "juridique")
        ok = attendu in result.tool_calls
        print(f"Q : {question}")
        print(f"  outil attendu : {attendu} | appelés : {result.tool_calls} | {'OK' if ok else 'ÉCHEC'}")
        print(f"  réponse : {result.answer}")
        print(f"  trace   : {result.trace_id}\n")
    get_client().flush()  # envoie les traces avant la fin du script


if __name__ == "__main__":
    main()
