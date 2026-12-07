"""Paquet lab.

Poste derrière un proxy TLS d'entreprise : truststore doit être injecté avant l'import de
langchain_mistralai, qui fige son contexte SSL (certifi) à l'import. Ce fichier s'exécute avant
tout module du paquet, donc avant config.py.
"""

import truststore

truststore.inject_into_ssl()
