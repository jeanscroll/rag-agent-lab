"""Bloc 7, étape 24 : des actions proposées par l'agent, validées par un humain, exécutées sans doublon.

C'est le cœur du volet 2 de Sistr, en miniature : l'agent ne fait rien de sensible lui-même.
Il PROPOSE un plan (une liste d'étapes), un humain le VALIDE, puis le code l'EXÉCUTE étape par
étape, s'arrête à la première erreur, et peut REPRENDRE sans rejouer ce qui a déjà réussi.

Cas d'usage du lab : « Escalade une réclamation au support et préviens le demandeur. » Deux
actions simulées, qui écrivent dans un fichier (aucun vrai envoi) :
- creer_ticket(sujet, resume) -> identifiant de ticket ;
- envoyer_message(destinataire, texte) -> identifiant de message.

Consignes :
1. propose_plan(question, ctx, model) : un appel à Claude avec un outil `proposer_plan` dont le
   schéma est la liste des étapes (outil, arguments, raison). L'agent n'a PAS accès aux outils
   d'action : il ne peut que proposer. Utilisez "strict": True pour des arguments valides.
2. Plan et étapes : statuts proposee -> validee -> en_cours -> executee | partiel | refusee |
   expiree ; étapes en_attente -> en_cours -> executee | echouee.
   Persistance : un fichier JSON par plan dans PLANS_DIR (une base, dans un vrai projet).
3. validate(plan_id, validator) : passage proposee -> validee SEULEMENT si le plan est encore
   proposee. Un second appel répond « déjà validé par X » (en base : UPDATE ... WHERE status = ...).
   Le valideur peut retirer une étape ou corriger une valeur : notez-le (`modified`), c'est
   l'indicateur « plans validés sans modification » de Sistr.
4. execute(plan_id) : étape par étape, dans l'ordre.
   - Clé d'idempotence = plan_id + rang de l'étape, enregistrée AVANT l'appel de l'action ;
     une étape déjà executee n'est jamais relancée.
   - Première erreur : l'étape passe echouee, le plan passe partiel, les suivantes restent
     en_attente.
5. resume(plan_id) : reprend à partir de l'étape échouée.
6. Expiration : un plan non validé expire après EXPIRY (consigne : 1 h si urgent, 24 h sinon,
   comme dans la spec Sistr) ; un plan expiré ne s'exécute pas.

Terminé quand : tests/test_claude_plan.py (sans réseau, propose_plan remplacé par une fausse
fonction) vérifie : une double validation n'exécute qu'une fois ; une panne à l'étape 2 laisse
l'étape 1 executee, la 2 echouee, la 3 en_attente ; resume() ne rejoue pas l'étape 1 ; un plan
expiré est refusé ; une étape retirée par le valideur n'est jamais exécutée.

Réflexion (entretien) : pourquoi la clé d'idempotence est-elle enregistrée AVANT l'action et pas
après ? Que se passe-t-il si le processus meurt entre l'action et l'enregistrement du résultat ?
(Indice : la réconciliation de la spec Sistr relit l'état réel.)
"""

import inspect
import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anthropic

logger = logging.getLogger(__name__)
PLANS_DIR = Path(__file__).resolve().parents[2] / ".plans"  # ignoré par Git
EXPIRY = {"urgent": timedelta(hours=1), "normal": timedelta(hours=24)}
MAX_ETAPES = 5

PLAN_SYSTEM = (
    "Tu proposes un plan d'actions pour la demande de l'utilisateur. Tu n'agis pas : tu appelles "
    "uniquement l'outil proposer_plan, avec une étape par action, dans l'ordre. Les actions "
    "possibles sont creer_ticket et envoyer_message. Chaque étape donne ses arguments en texte "
    "JSON (arguments_json) et une raison courte."
)

# Consigne 1 : l'agent ne reçoit AUCUN outil d'action, seulement celui-ci. Les arguments sont
# passés en texte JSON pour rester dans le mode strict ; _etape les vérifie ensuite.
PLAN_TOOL = {
    "name": "proposer_plan",
    "description": "Propose un plan d'étapes à valider par un humain. N'exécute rien.",
    "input_schema": {
        "type": "object",
        "properties": {
            "etapes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "outil": {
                            "type": "string",
                            "enum": ["creer_ticket", "envoyer_message"],
                        },
                        "arguments_json": {
                            "type": "string",
                            "description": "Objet JSON des arguments.",
                        },
                        "raison": {"type": "string"},
                    },
                    "required": ["outil", "arguments_json", "raison"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["etapes"],
        "additionalProperties": False,
    },
    "strict": True,
}


# Actions simulées : elles écrivent dans un journal, aucun vrai envoi.
def _journaliser(entree: dict) -> None:
    PLANS_DIR.mkdir(parents=True, exist_ok=True)
    with (PLANS_DIR / "actions.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entree, ensure_ascii=False) + "\n")


def creer_ticket(sujet: str, resume: str) -> str:
    ticket = f"TCK-{uuid.uuid4().hex[:8]}"
    _journaliser(
        {"action": "creer_ticket", "id": ticket, "sujet": sujet, "resume": resume}
    )
    return ticket


def envoyer_message(destinataire: str, texte: str) -> str:
    message = f"MSG-{uuid.uuid4().hex[:8]}"
    _journaliser(
        {
            "action": "envoyer_message",
            "id": message,
            "destinataire": destinataire,
            "texte": texte,
        }
    )
    return message


ACTIONS = {"creer_ticket": creer_ticket, "envoyer_message": envoyer_message}


def _now() -> datetime:
    return datetime.now(UTC)


def _chemin(plan_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", plan_id):
        raise ValueError("identifiant de plan invalide")
    return PLANS_DIR / f"{plan_id}.json"


def _save(plan: dict) -> None:
    PLANS_DIR.mkdir(parents=True, exist_ok=True)
    _chemin(plan["id"]).write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load(plan_id: str) -> dict:
    return json.loads(_chemin(plan_id).read_text(encoding="utf-8"))


def _expire(plan: dict) -> bool:
    limite = datetime.fromisoformat(plan["created_at"]) + EXPIRY[plan["urgency"]]
    return plan["status"] == "proposee" and _now() > limite


def _etape(rang: int, etape: dict) -> dict:
    """Vérifie une étape proposée (outil connu, arguments qui correspondent) avant de l'enregistrer."""
    outil = etape["outil"]
    if outil not in ACTIONS:
        raise ValueError(f"outil inconnu : {outil}")
    arguments = json.loads(etape["arguments_json"])
    inspect.signature(ACTIONS[outil]).bind(
        **arguments
    )  # TypeError si les arguments ne collent pas
    return {
        "rang": rang,
        "outil": outil,
        "arguments": arguments,
        "raison": etape["raison"],
        "statut": "en_attente",
        "cle": None,
        "resultat": None,
    }


def propose_plan(
    question: str, ctx, model: str, urgency: str = "normal", client=None
) -> str:
    """Demande un plan à Claude, l'enregistre au statut proposee ; renvoie son identifiant."""
    client = client or anthropic.Anthropic()
    reponse = client.messages.create(
        model=model,
        max_tokens=2000,
        system=PLAN_SYSTEM,
        tools=[PLAN_TOOL],
        messages=[{"role": "user", "content": question}],
    )
    appel = next(
        (
            b
            for b in reponse.content
            if b.type == "tool_use" and b.name == "proposer_plan"
        ),
        None,
    )
    if appel is None:
        raise ValueError("le modèle n'a pas proposé de plan")
    etapes_brutes = appel.input["etapes"]
    if not 1 <= len(etapes_brutes) <= MAX_ETAPES:
        raise ValueError(f"un plan compte entre 1 et {MAX_ETAPES} étapes")
    plan = {
        "id": uuid.uuid4().hex,
        "question": question,
        "user_id": ctx.user_id,
        "urgency": urgency,
        "created_at": _now().isoformat(),
        "status": "proposee",
        "validated_by": None,
        "validated_at": None,
        "modified": False,
        "steps": [_etape(i, e) for i, e in enumerate(etapes_brutes, start=1)],
    }
    _save(plan)
    return plan["id"]


def validate(
    plan_id: str, validator: str, remove_steps: list[int] | None = None
) -> str:
    """Valide un plan encore proposé ; renvoie un message (validé, ou déjà validé par X).

    Le valideur peut retirer des étapes (statut « retiree », jamais exécutées) : le plan est alors
    marqué `modified`, l'indicateur « validé sans modification » de Sistr.
    """
    plan = _load(plan_id)
    if plan["status"] != "proposee":
        if plan["validated_by"]:
            return f"déjà validé par {plan['validated_by']}"
        return f"plan {plan['status']} : validation impossible"
    if _expire(plan):
        plan["status"] = "expiree"
        _save(plan)
        return "plan expiré : validation refusée"
    retirees = set(remove_steps or [])
    for etape in plan["steps"]:
        if etape["rang"] in retirees and etape["statut"] == "en_attente":
            etape["statut"] = "retiree"
            plan["modified"] = True
    plan.update(
        status="validee", validated_by=validator, validated_at=_now().isoformat()
    )
    _save(plan)
    return f"plan validé par {validator}" + (" (modifié)" if plan["modified"] else "")


def execute(plan_id: str) -> str:
    """Exécute un plan validé, étape par étape ; renvoie le statut final du plan.

    Idempotence : une étape est marquée « en_cours » (avec sa clé plan_id:rang) AVANT l'appel de
    l'action. Un plan resté « en_cours » après un arrêt brutal n'est pas relancé ici (il tourne
    peut-être encore) : c'est resume() qui le reprend, sur demande.
    """
    plan = _load(plan_id)
    if plan["status"] == "proposee":
        if _expire(plan):
            plan["status"] = "expiree"
            _save(plan)
        else:
            return "plan non validé : exécution refusée"
    if plan["status"] == "expiree":
        return "plan expiré : exécution refusée"
    if plan["status"] == "executee":
        return "executee"
    if plan["status"] == "partiel":
        return "partiel : voir resume()"
    if plan["status"] != "validee":
        return f"plan {plan['status']} : rien à exécuter"

    plan["status"] = "en_cours"
    _save(plan)

    for etape in plan["steps"]:
        if etape["statut"] != "en_attente":
            continue  # executee, retiree, echouee ou a_verifier : jamais rejouée ici
        etape["cle"] = f"{plan_id}:{etape['rang']}"
        etape["statut"] = "en_cours"
        _save(plan)
        try:
            etape["resultat"] = ACTIONS[etape["outil"]](**etape["arguments"])
        except (
            Exception
        ) as exc:  # toute panne d'action arrête le plan, pas seulement celles prévues
            logger.exception(
                "action en échec : plan %s, étape %s", plan_id, etape["rang"]
            )
            etape["statut"] = "echouee"
            etape["resultat"] = f"{type(exc).__name__}: {exc}"
            plan["status"] = "partiel"
            _save(plan)
            return "partiel"  # arrêt à la première erreur ; les étapes suivantes restent en_attente
        etape["statut"] = "executee"
        _save(plan)

    bloquees = [e for e in plan["steps"] if e["statut"] in ("echouee", "a_verifier")]
    plan["status"] = "partiel" if bloquees else "executee"
    _save(plan)
    return plan["status"]


def resume(plan_id: str) -> str:
    """Reprend un plan partiel ou interrompu, sans rejouer ce qui a pu réussir.

    Un plan resté « en_cours » a été interrompu : à n'appeler que si plus aucun processus ne
    l'exécute. L'étape coupée en pleine action devient « a_verifier » (voir confirm).
    """
    plan = _load(plan_id)
    if plan["status"] == "en_cours":
        for etape in plan["steps"]:
            if etape["statut"] == "en_cours":
                etape["statut"] = "a_verifier"
        plan["status"] = "partiel"
        _save(plan)
    if plan["status"] != "partiel":
        return f"rien à reprendre (plan {plan['status']})"
    if any(e["statut"] == "a_verifier" for e in plan["steps"]):
        return "étape à vérifier à la main avant reprise : l'action a peut-être déjà eu lieu"
    for etape in plan["steps"]:
        if etape["statut"] == "echouee":
            etape["statut"] = "en_attente"
            etape["resultat"] = None
    plan["status"] = "validee"
    _save(plan)
    return execute(plan_id)


def confirm(plan_id: str, rang: int, done: bool, verifier: str) -> str:
    """Un humain tranche une étape « a_verifier » après avoir regardé l'état réel.

    done=True : l'action a eu lieu, elle ne sera pas rejouée. done=False : elle repart en attente.
    Dans les deux cas, resume() poursuit ensuite le plan.
    """
    plan = _load(plan_id)
    etape = next((e for e in plan["steps"] if e["rang"] == rang), None)
    if plan["status"] != "partiel" or etape is None or etape["statut"] != "a_verifier":
        return "rien à confirmer pour cette étape"
    etape["statut"] = "executee" if done else "en_attente"
    etape["verifie_par"] = verifier
    _save(plan)
    return f"étape {rang} {etape['statut']} (vérifiée par {verifier})"
