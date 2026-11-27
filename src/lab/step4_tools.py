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
"""


def build_agent():
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
