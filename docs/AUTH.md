# Bloc 6 : une vraie identité (OAuth, Entra ID) et un serveur MCP en HTTP

Objectif : remplacer l'identité simulée (`X-User-Id` comparé à une table en dur) par un jeton OAuth signé par Microsoft Entra ID, vérifié par le serveur, puis exposer le serveur MCP en HTTP avec cette même identité. C'est la limite n°1 du README, et la question presque certaine d'un entretien FDE : « en production, qui authentifie l'utilisateur, et comment l'agent sait-il ce qu'il a le droit de lire ? »

Fil conducteur : **l'équipe vient toujours de l'identité vérifiée, jamais de la requête ni du modèle.** C'était vrai avec une table simulée ; ça doit rester vrai avec un vrai jeton.

## Avant de commencer (45 min)

1. **Tenant** : le tenant Entra ID de votre abonnement Azure (bloc 3). Vous devez pouvoir y inscrire des applications et y créer des utilisateurs de test. Ne faites pas ces essais dans le tenant d'un client.
2. **Inscription de l'API** (portail Entra ID > Inscriptions d'applications > Nouvelle inscription), nom `rag-agent-lab-api`, comptes de ce tenant uniquement :
   - **Exposer une API** : URI d'ID d'application `api://<client-id>`, puis une portée `access_as_user` (consentement administrateur et utilisateur).
   - **Rôles d'application** : `juridique`, `numerique`, `direction`, `test`, types de membres « Utilisateurs/Groupes ». La valeur du rôle est le nom de l'équipe : c'est elle qui arrivera dans la revendication `roles`.
   - **Manifeste** : demandez des jetons **v2** (`requestedAccessTokenVersion: 2`, selon la version du manifeste : vérifiez le nom exact dans la documentation). Sans ça, l'émetteur et l'audience ne sont pas ceux qu'attend `auth.py` (piège n°1).
3. **Utilisateurs de test** : créez alice, carla et dan dans le tenant (pas des comptes réels). Applications d'entreprise > `rag-agent-lab-api` > Utilisateurs et groupes : alice → `juridique` ; carla → `juridique` et `direction` ; dan → `direction`.
4. **Obtenir un jeton**, deux options :
   - Azure CLI : dans « Exposer une API », ajoutez l'Azure CLI comme application cliente autorisée (son identifiant est dans la documentation Microsoft), puis `az login` avec alice et `az account get-access-token --scope api://<client-id>/access_as_user --query accessToken -o tsv` ;
   - ou une petite application cliente publique avec MSAL (flux par code d'appareil). Plus long, mais c'est ce que ferait une vraie application.
   Décodez le jeton obtenu (jwt.ms, ou `jwt.decode(..., options={"verify_signature": False})` en local) et vérifiez `iss`, `aud`, `scp`, `roles`, `oid`, `exp` **avant** d'écrire le code.
5. **Paquet** : `uv add "pyjwt[crypto]"` (en cas d'erreur de certificat : `--system-certs`).
6. **Variables** : section « Bloc 6 » de `.env` (modèle dans `.env.example`). Aucune n'est secrète : l'API vérifie des jetons, elle n'en demande pas. Avec `AUTH_MODE=entra`, l'application refuse de démarrer si `ENTRA_TENANT_ID` ou `ENTRA_AUDIENCE` est vide : c'est voulu, pour ne jamais vérifier de jetons contre une configuration incomplète.

## Étapes

| Étape | Fichier | Ce que vous apprenez | Terminé quand |
|---|---|---|---|
| 19 | `src/lab/auth.py` | Vérifier un jeton OAuth : signature (clés publiques JWKS), audience, émetteur, expiration, portée ; rôles d'application → équipes | `tests/test_auth.py` passe sans réseau (9 cas, voir les consignes) ; un vrai jeton d'alice donne `groups=["juridique"]` |
| 20 | `src/lab/api.py` | Remplacer `current_user` (X-User-Id) par un jeton Bearer ; les droits viennent du jeton | Sans jeton : 401 ; jeton d'alice : réponses citant seulement `juridique/` ; un thread créé par alice est refusé à carla (403) ; la CI passe toujours |
| 21 | `src/lab/mcp_http.py` | Serveur MCP en HTTP (streamable HTTP) comme serveur de ressources OAuth ; découverte (RFC 9728) ; outils sans paramètre `team` | 401 sans jeton ; alice ne lit jamais `numerique/` ; `list_teams` ne montre que ses équipes ; Claude Code se connecte avec le jeton |

### Étape 20 : consignes courtes

1. `AUTH_MODE` : `entra` (jeton Bearer, par défaut en production) ou `simulated` (X-User-Id, gardé pour la CI et l'évaluation, qui n'ont pas de tenant). Une seule dépendance FastAPI, `current_identity`, choisit selon ce réglage et renvoie une `Identity`.
2. Mode `entra` : `fastapi.security.HTTPBearer(auto_error=False)`, puis `auth.verify_token`. Erreur : 401 avec l'en-tête `WWW-Authenticate: Bearer`. Message générique : ne dites jamais à l'appelant **pourquoi** le jeton est refusé.
3. Les équipes viennent de `identity.groups`, plus de `USER_GROUPS`. Aujourd'hui, l'état du graphe ne porte que `user_id`, et l'outil retrouve les groupes dans la table : ajoutez `groups` à l'état (étape 5), et faites-le lire par l'outil. La table ne sert plus qu'au mode `simulated`.
4. La propriété des threads repose sur `identity.user_id` (`oid`), pas sur le nom.

### Pièges probables

1. **Émetteur `https://sts.windows.net/...` au lieu de `.../v2.0`** : l'API délivre des jetons v1. Corrigez le manifeste (étape « Avant de commencer », point 2), pas le code.
2. **Audience** : en v2, `aud` vaut l'identifiant client de l'API (un GUID) ; en v1, l'URI `api://...`. Lisez le jeton, puis réglez `ENTRA_AUDIENCE`.
3. **Pas de revendication `roles`** : l'utilisateur n'est affecté à aucun rôle, ou le jeton a été obtenu avant l'affectation. Redemandez un jeton.
4. **Jeton pour Microsoft Graph** (`aud` = `00000003-...`) : vous avez demandé le mauvais scope. C'est un jeton signé par Entra ID comme les autres, mais il n'est pas destiné à votre API : `verify_token` le refuse à cause de l'audience (AuthError), et non de la signature.
5. **Horloge** : un jeton « pas encore valide » ou « expiré » de quelques secondes vient d'un décalage d'horloge. PyJWT accepte une marge (`leeway`) : gardez-la petite.

## Réflexion (entretien)

- **Révocation** : un jeton vit environ une heure. Que se passe-t-il quand on retire alice du rôle `juridique` ? (Pistes : durée de vie courte, vérification des rôles côté serveur à chaque requête pour les données sensibles, évaluation continue de l'accès.)
- **Groupes du client** : chez un client qui gère les droits par groupes de sécurité, comment passer des GUID de groupes aux équipes, et que faire au-delà de la limite de groupes dans le jeton ?
- **Agent dans le cloud** : l'agent ADK appelle le serveur MCP pour le compte de l'utilisateur. Jeton de l'utilisateur transmis (on-behalf-of), ou jeton de service ? Que perd-on avec un jeton de service ?

## À la fin

- Mettez à jour le README : section « Limites connues » (l'identité n'est plus simulée), nouvelles variables, pièges rencontrés, et une phrase dans « Ce qui est démontré ».
- Phrase CV visée : « Identité OAuth 2.0 (Microsoft Entra ID) vérifiée côté serveur, droits par rôles d'application, et serveur MCP en HTTP protégé, sans paramètre d'équipe exposé au modèle ».
