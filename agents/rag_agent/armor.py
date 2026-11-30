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

import functools
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models import LlmRequest, LlmResponse
from google.cloud import modelarmor_v1
from google.genai import types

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


# Panne de Model Armor (timeout, 403, 5xx) : on ferme. La question est refusée, et un passage
# qui n'a pas pu être contrôlé est écarté : on préfère une réponse absente à un contenu non filtré.
# Coût : pendant une panne, l'agent refuse tout ; c'est visible dans les logs et dans l'évaluation.
MAX_WORKERS = 8
_ARMOR_LOG_PREFIX = "model_armor"


@functools.cache
def _client():
    """Client Model Armor unique, au point d'accès régional."""
    return modelarmor_v1.ModelArmorClient(client_options={"api_endpoint": API_ENDPOINT})


def is_flagged(text: str) -> bool:
    """True si Model Armor signale le texte (injection, jailbreak, URL malveillante...)."""
    request = modelarmor_v1.SanitizeUserPromptRequest(
        name=TEMPLATE_NAME,
        user_prompt_data=modelarmor_v1.DataItem(text=text),
    )
    response = _client().sanitize_user_prompt(request=request)
    flagged = (
        response.sanitization_result.filter_match_state
        == modelarmor_v1.FilterMatchState.MATCH_FOUND
    )
    # Journal sans le texte lui-même : il peut contenir des données personnelles.
    log.info(
        "%s: verdict=%s longueur=%d",
        _ARMOR_LOG_PREFIX,
        "signalé" if flagged else "ok",
        len(text),
    )
    return flagged


def _is_flagged_or_closed(text: str) -> bool:
    """is_flagged, mais une panne compte comme signalée (politique fermée)."""
    try:
        return is_flagged(text)
    except Exception:
        log.exception("%s: panne, passage écarté par précaution", _ARMOR_LOG_PREFIX)
        return True


def flag_passages(texts: list[str]) -> list[bool]:
    """Un verdict par passage, dans l'ordre d'origine ; appels en parallèle."""
    if not texts:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(texts))) as pool:
        # executor.map garde l'ordre d'entrée, même si les réponses arrivent dans le désordre.
        return list(pool.map(_is_flagged_or_closed, texts))


def _last_user_text(llm_request: LlmRequest) -> str | None:
    """Texte de la dernière question utilisateur, ou None si le dernier tour est une réponse d'outil."""
    for content in reversed(llm_request.contents or []):
        if content.role != "user":
            continue
        # Une réponse d'outil n'a pas de texte à contrôler : ses passages ont déjà été filtrés.
        if any(part.function_response for part in content.parts or []):
            return None
        texts = [part.text for part in content.parts or [] if part.text]
        return "\n".join(texts) if texts else None
    return None


def armor_before_model(callback_context, llm_request: LlmRequest) -> LlmResponse | None:
    """Callback ADK : refuse une question signalée avant tout appel au modèle."""
    question = _last_user_text(llm_request)
    if question is None:
        return None
    try:
        flagged = is_flagged(question)
    except Exception:
        log.exception(
            "%s: panne sur la question, refus par précaution", _ARMOR_LOG_PREFIX
        )
        flagged = True
    if not flagged:
        return None
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=MSG_INJECTION)])
    )
