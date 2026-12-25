### Fixed

- `statcan_pumf_`: a ZIP address with a query, fragment or percent-encoding is read as the
  plain address, so variants no longer download the same archive again. At most three
  microdata downloads run at once; a further one is refused with a message to retry.
- French planner texts: "Pour un ratio" (said "rapport"), inventory "revised back to 1990"
  and releases "back to 2012" (said "until"), and "déclarants" for tax filers.
- `skills/maplestats/SKILL.md`: the header is valid YAML again.
