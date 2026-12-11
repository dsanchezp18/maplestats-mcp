### Changed

- Website: one brand red, #d8261c, the logo's red, for links, buttons, charts
  and the Payroll page (was #c8221a). The light grey panel is one step lighter
  (#f4f4f2) so red links on it keep 4.5:1 contrast.
- Website: one chart blue, #3b6fb6 (#5e8fdc in dark mode); the Payroll page
  and the chat demo now use the site's first two chart colours.
- Website: the Payroll page's tables use the site's table style
  (`chart-table`); unused colour tokens are removed from `site.css` and
  `--amber`, which holds a red, is renamed `--signal`.
- Website: the test for outside requests now also catches protocol-relative
  addresses and allows exactly one script host, GoatCounter's gc.zgo.at,
  which the privacy page names.
- Chat demo: marked and DOMPurify are served from the demo itself
  (`chat/static/vendor/`, still pinned by hash) instead of cdnjs; the brand,
  body text, legend swatches and code blocks use the website's sizes and
  square corners, and the demo serves IBM Plex Mono for code and the brand
  tag.
- AGENTS.md states which no-break space the build puts before each French
  punctuation mark.
