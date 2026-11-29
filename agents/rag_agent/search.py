"""Bloc 4, étape 13 (partie 2) : l'outil de recherche Vertex AI Search, filtré par l'identité.

La partie 1 (src/lab/step13_vertex_ingest.py) a rempli le data store.

Deux façons de brancher Vertex AI Search dans ADK :
- VertexAiSearchTool(data_store_id=...) : outil intégré, 3 lignes, citations dans
  event.grounding_metadata. Son filtre est fixé à la construction : il ne connaît pas l'utilisateur.
  Essayez-le d'abord (10 min) dans un agent jetable pour voir le résultat « clé en main ».
- Votre propre outil (ce fichier) : vous appelez l'API Discovery Engine, vous construisez le filtre
  à partir de l'utilisateur, et vous renvoyez des passages numérotés avec source et page.
  C'est la version à garder : même logique que l'étape 10 sur Azure.

Consignes :
1. user_groups(user_id) : même table que l'étape 10, copiée ici exprès (l'agent déployé
   n'embarque pas le paquet lab). Utilisateur inconnu -> [] -> aucun résultat, jamais tout.
2. security_filter(groups) : filtre Vertex AI Search sur group_ids,
   syntaxe group_ids: ANY("juridique", "direction"). Validez chaque groupe avec GROUP_RE avant
   de l'insérer, sinon c'est une injection dans le filtre.
3. search_docs(question, tool_context) :
   - l'utilisateur vient de tool_context (tool_context.user_id ; selon la version d'ADK,
     tool_context.invocation_context.user_id), JAMAIS d'un argument rempli par le modèle ;
   - SearchServiceClient (google.cloud.discoveryengine_v1), serving_config du data store
     (VERTEX_SEARCH_SERVING_CONFIG), filter=security_filter(...), page_size=K, et le mode
     passages (content_search_spec avec search_result_mode CHUNKS) plutôt que documents entiers ;
   - attention à l'emplacement : un data store `eu` s'interroge via le point d'accès
     eu-discoveryengine.googleapis.com (client_options), pas le point d'accès global ;
   - source = chemin équipe/fichier.pdf (déduit de l'URI gs://), page = début du passage ;
   - renvoie {"passages": [{"n": 1, "source": ..., "page": ..., "texte": ...}, ...]}.
   Le paramètre tool_context n'apparaît pas dans la déclaration envoyée au modèle :
   le modèle ne voit que `question` (et la docstring, qui sert de description d'outil).
4. Dans adk web, l'utilisateur s'appelle « user » : ajoutez-le temporairement à USER_GROUPS,
   ou testez alice / carla via le Runner (étape 15), où vous choisissez le user_id.

Terminé quand : alice ne reçoit jamais de passage numerique/, même en le demandant explicitement
(« cherche dans le rapport du Sénat »), et carla reçoit juridique + direction.
Piège documenté : VertexAiRagRetrieval (RAG Engine) doit être le SEUL outil de son agent ;
VertexAiSearchTool aussi, sauf bypass_multi_tools_limit=True. Un outil maison n'a pas cette limite.
"""

import os
import re

from google.adk.tools import ToolContext

REFUSAL = "Je ne trouve pas cette information dans les documents"
K = 4
GROUP_RE = re.compile(r"^[a-z0-9_-]+$")

# Copie de lab.step10_ai_search (simulation de l'identité, à remplacer par l'annuaire du client).
USER_GROUPS = {
    "alice": ["juridique"],
    "bob": ["numerique"],
    "carla": ["juridique", "direction"],
    "dan": ["direction"],
    "erin": ["test"],  # équipe de test : contient le PDF piégé (étape 11)
}

# Exemple : projects/<numéro>/locations/eu/collections/default_collection/dataStores/<id>/servingConfigs/default_config
SERVING_CONFIG = os.getenv("VERTEX_SEARCH_SERVING_CONFIG", "")


def user_groups(user_id: str) -> list[str]:
    """Groupes de l'utilisateur ; inconnu -> liste vide."""
    raise NotImplementedError


def security_filter(groups: list[str]) -> str:
    """Filtre Vertex AI Search sur group_ids ; ValueError si un groupe est invalide."""
    raise NotImplementedError


def search_docs(question: str, tool_context: ToolContext) -> dict:
    """Cherche dans les documents internes auxquels l'utilisateur a accès.

    Renvoie des passages numérotés avec leur source et leur page. Utilise cet outil pour
    toute question sur le contenu des documents, puis cite les numéros [n] des passages utilisés.

    Args:
        question: la question de l'utilisateur, reformulée si besoin pour la recherche.
    """
    raise NotImplementedError
