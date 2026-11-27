"""Étape 7 (jour 3) : évaluation sur le jeu de référence.

Consignes :
1. Complétez eval/questions.jsonl avec 15 à 20 questions sur VOS documents :
   au moins 3 hors corpus et 3 « pièges » (formulation ambiguë, autre équipe).
2. Pour chaque question, mesurez :
   - pertinence de la recherche : expected_sources présentes dans les citations ?
   - fidélité : la réponse s'appuie-t-elle sur les passages ? (LLM juge : un second
     appel au modèle qui note de 0 à 1 avec une justification) ;
   - refus correct sur les questions hors corpus.
3. Envoyez les scores dans Langfuse (scores sur la trace, ou un dataset + une
   « experiment » par version : voir la doc Langfuse Datasets).
4. Ce test échoue si le score moyen passe sous un seuil : c'est votre non-régression.

Terminé quand : `uv run pytest` donne un score par critère, visible aussi dans Langfuse.
"""

import pytest


# xfail strict : tant que l'étape 7 n'est pas faite, la suite affiche « 1 xfailed »
# (et non un « passed » trompeur). Une fois l'évaluation écrite, retirez ce marqueur.
@pytest.mark.xfail(raises=NotImplementedError, strict=True, reason="À implémenter à l'étape 7")
def test_reference_set() -> None:
    raise NotImplementedError
