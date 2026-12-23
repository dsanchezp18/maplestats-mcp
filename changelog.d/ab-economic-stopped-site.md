### Fixed

- `ab_economic_*`: when the Government of Alberta's site is switched off (Azure answers
  HTTP 403, "This web app is stopped"), the error is coded `[upstream_unavailable]` and says
  so, where it was `[upstream_error]` with a piece of the page's HTML.
