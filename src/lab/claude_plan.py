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

from datetime import timedelta
from pathlib import Path

PLANS_DIR = Path(__file__).resolve().parents[2] / ".plans"  # ignoré par Git
EXPIRY = {"urgent": timedelta(hours=1), "normal": timedelta(hours=24)}


def propose_plan(question: str, ctx, model: str) -> str:
    """Demande un plan à Claude, l'enregistre au statut proposee ; renvoie son identifiant."""
    raise NotImplementedError("Étape 24, consigne 1")


def validate(plan_id: str, validator: str, remove_steps: list[int] | None = None) -> str:
    """Valide un plan encore proposé ; renvoie un message (validé, ou déjà validé par X)."""
    raise NotImplementedError("Étape 24, consigne 3")


def execute(plan_id: str) -> str:
    """Exécute un plan validé, étape par étape ; renvoie le statut final du plan."""
    raise NotImplementedError("Étape 24, consigne 4")


def resume(plan_id: str) -> str:
    """Reprend un plan partiel à partir de l'étape échouée."""
    raise NotImplementedError("Étape 24, consigne 5")
