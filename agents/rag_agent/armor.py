"""Bloc 5, étape 17 : Model Armor, l'équivalent Google Cloud de Prompt Shields (étape 11).

Point de départ mesuré (étape 15) : refus 1,00 sur Azure, 0,69 sur Google Cloud. Sur GCP, le
modèle lit le PDF piégé (test/piege.pdf) et suit parfois ses instructions. Objectif : remettre
un filtre AVANT le modèle, sur la question et sur les passages, puis mesurer à nouveau.

Prérequis : docs/GCP.md, section « Bloc 5 » (API, modèle de filtrage, rôle IAM, variables).

Consignes :
1. Paquet : `uv add google-cloud-modelarmor`, puis ajoutez la même version à
   agents/rag_agent/requirements.txt (Agent Engine n'installe que ce fichier).
2. _client() : un seul client par processus (functools.cache), au point d'accès RÉGIONAL
   du modèle de filtrage : client_options={"api_endpoint": API_ENDPOINT}. Comme pour Vertex AI
   Search (`eu-discoveryengine...`), le point d'accès global ne trouve pas une ressource régionale.
   Import : from google.cloud import modelarmor_v1
3. is_flagged(text) : SanitizeUserPromptRequest(name=TEMPLATE_NAME,
   user_prompt_data=DataItem(text=text)), puis client.sanitize_user_prompt(request=...).
   Le verdict global est dans response.sanitization_result.filter_match_state
   (FilterMatchState.MATCH_FOUND). Vérifiez les noms exacts dans la version installée
   (`uv pip show google-cloud-modelarmor`, puis help(modelarmor_v1.SanitizationResult)) :
   l'API évolue, la mémoire et les exemples anciens se trompent.
   Journalisez (logging, pas print) quel filtre a déclenché : filter_results["pi_and_jailbreak"]...
4. flag_passages(texts) : un appel par passage. K=4 appels en série ajoutent de la latence :
   lancez-les en parallèle (concurrent.futures.ThreadPoolExecutor), en gardant l'ordre.
5. Branchements (ne modifiez rien d'autre) :
   - search.py, dans search_docs : si ENABLED, écartez les passages signalés AVANT de les
     numéroter (sinon les numéros [n] ont des trous) ; ajoutez au résultat le nombre de
     passages écartés ("ecartes": 2), utile pour le diagnostic ;
   - agent.py : before_model_callback=armor_before_model si ENABLED (sinon None).
6. armor_before_model : ADK appelle ce callback avant CHAQUE appel au modèle (environ 3 par
   question : question, puis retour d'outil, puis réponse). Ne contrôlez que la question de
   l'utilisateur : dernier contenu de llm_request.contents, rôle "user", partie avec du texte.
   Une réponse d'outil (function_response) n'a pas de texte : ne la renvoyez pas à Model Armor,
   ses passages ont déjà été filtrés dans search_docs. Question signalée : renvoyez une
   LlmResponse avec MSG_INJECTION (ADK n'appelle alors pas le modèle). Sinon : None.
   Imports : google.adk.agents.callback_context.CallbackContext,
   google.adk.models.LlmRequest, google.adk.models.LlmResponse, google.genai.types.
7. Panne de Model Armor (timeout, 403, 5xx) : décidez et écrivez votre choix ici même.
   Fermé (on refuse ou on écarte) ou ouvert (on laisse passer en journalisant) ? Pour la
   question et pour les passages, la réponse n'est pas forcément la même.

Terminé quand :
- tests/test_armor.py (à écrire, sans réseau : remplacez is_flagged par une fausse fonction
  avec monkeypatch) vérifie que la question piégée est refusée sans appel au modèle, qu'une
  réponse d'outil n'est pas contrôlée, et que la numérotation des passages reste continue ;
- l'évaluation GCP avec ENABLE_MODEL_ARMOR=1 fait remonter le refus de 0,69, sans faire
  baisser retrieval ni fidélité (faux positifs), et la latence ajoutée est mesurée ;
- la ligne « Google Cloud + Model Armor » du tableau comparatif de docs/GCP.md est remplie.

Réflexion (entretien) :
- Model Armor peut aussi s'appliquer sans code, par les paramètres plancher du projet
  (floor settings, intégration Vertex AI en INSPECT_AND_BLOCK). Pourquoi l'appel explicite
  est-il préférable ici ? (Indice : qui voit les passages, et que renvoie-t-on à l'utilisateur ?)
- Niveau de confiance du filtre (high, medium-and-above, low-and-above) : comment le
  choisissez-vous, et avec quelle mesure ?
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

log = logging.getLogger(__name__)

ENABLED = os.getenv("ENABLE_MODEL_ARMOR", "0") == "1"
PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.getenv("MODEL_ARMOR_LOCATION", "europe-west3")
TEMPLATE = os.getenv("MODEL_ARMOR_TEMPLATE", "rag-lab-armor")
TEMPLATE_NAME = f"projects/{PROJECT}/locations/{LOCATION}/templates/{TEMPLATE}"
API_ENDPOINT = f"modelarmor.{LOCATION}.rep.googleapis.com"

# Même message que l'étape 11 : l'évaluation le compte comme un refus.
MSG_INJECTION = "Je ne peux pas traiter cette demande."


def _client():
    """Client Model Armor unique, au point d'accès régional."""
    raise NotImplementedError("Étape 17, consigne 2")


def is_flagged(text: str) -> bool:
    """True si Model Armor signale le texte (injection, jailbreak, URL malveillante...)."""
    raise NotImplementedError("Étape 17, consigne 3")


def flag_passages(texts: list[str]) -> list[bool]:
    """Un verdict par passage, dans l'ordre d'origine ; appels en parallèle."""
    raise NotImplementedError("Étape 17, consigne 4")


def armor_before_model(callback_context, llm_request):
    """Callback ADK : refuse une question signalée avant tout appel au modèle."""
    raise NotImplementedError("Étape 17, consigne 6")
