"""Constants for Corporations Canada's bulk export of individuals with significant control.

The bulk endpoint and its four dataset names come from ISED's API Catalogue as
described by Patrick Little (patlittle.github.io, 2026-12-13); the `expanded`
dataset is the one that carries `controlStatements`. Not yet called from this
project: see the module docstring in client.py for what still needs a live check.
"""

GATEWAY_HOST = "apigateway-passerelledapi.ised-isde.canada.ca"
BULK_DATASET = "expanded"
BULK_URL = f"https://{GATEWAY_HOST}/cc/api/v1/bulk/corporations/{BULK_DATASET}/data"

RATE_LIMIT_SOURCE = "ised-control"
# The Public Plan allows 60 requests a minute; one snapshot is one request.
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 1.0

# A 500 MB stream needs far longer than the shared 30 s timeout.
DOWNLOAD_TIMEOUT_SECONDS = 900.0

KEY_SIGNUP_URL = "https://api.ised-isde.canada.ca/en"
DOCS_URL = "https://api.ised-isde.canada.ca/en/docs?api=corporations"
REGISTRY_PAGE_URL = "https://ised-isde.canada.ca/cc/lgcy/fdrlCrpDtls.html?corpId="

# The ISED codes the bulk export uses for a corporation with no named individual,
# paired with BODS 0.4 reasons, as mapped in Patrick Little's explorer.
NO_DISCLOSURE_REASONS: dict[str, tuple[str, str, str]] = {
    "NO_INDIVIDUALS": (
        "noBeneficialOwners",
        "No individuals with significant control reported",
        "Aucun particulier ayant un contrôle important déclaré",
    ),
    "NONE_IDENTIFIABLE": (
        "subjectUnableToConfirmOrIdentifyBeneficialOwner",
        "No individuals could be identified",
        "Aucun particulier n'a pu être identifié",
    ),
    "PUBLIC_CORP": (
        "subjectExemptFromDisclosure",
        "Public corporation exemption",
        "Exemption visant les sociétés publiques",
    ),
    "REPORTING_ISSUER": (
        "subjectExemptFromDisclosure",
        "Reporting issuer exemption",
        "Exemption visant les émetteurs assujettis",
    ),
    "CROWN_CORP": (
        "subjectExemptFromDisclosure",
        "Crown corporation exemption",
        "Exemption visant les sociétés d'État",
    ),
}
