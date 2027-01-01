"""Transfer payments in the Public Accounts of Canada, by recipient and by program.

The Receiver General publishes one CSV a fiscal year; constants.py records its layouts.
"""

MODULE_NAME = "public_accounts"
MODULE_DESCRIPTION = (
    "Public Accounts of Canada, detailed transfer payments (one file a fiscal year since "
    "2002-2003 on open.canada.ca, tools prefixed public_accounts_): what the federal "
    "government paid each recipient in the year, by recipient, department, program and "
    "province, and each program's total spending. These are payments made; disclosure_ has "
    "the value of grant and contribution agreements. Payments under $100,000 are published as "
    "one line per program. Open Government Licence - Canada."
)
MODULE_DESCRIPTION_FR = (
    "Comptes publics du Canada, paiements de transfert détaillés (un fichier par exercice "
    "depuis 2002-2003 sur ouvert.canada.ca, outils préfixés public_accounts_) : ce que le "
    "gouvernement fédéral a versé à chaque bénéficiaire dans l'exercice, par bénéficiaire, "
    "ministère, programme et province, et les dépenses totales de chaque programme. Il s'agit "
    "de paiements versés ; disclosure_ donne la valeur des ententes de subventions et de "
    "contributions. Les paiements inférieurs à 100 000 $ sont publiés en une seule ligne par "
    "programme. Licence du gouvernement ouvert - Canada."
)
