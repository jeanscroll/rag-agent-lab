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
"""


def build_graph():
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
