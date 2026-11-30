### Fixed

- `calc_rank` and `calc_count_changes`: the unit no longer keeps StatCan's scale words
  while the values are in full units. Ranking Labour Force Survey employment answered
  `unit` "Persons in thousands" beside 4,600,000, which read as 4.6 billion; it now
  says "Persons", as `calc_ratio` already did. `calc_count_changes` gives `change_unit`
  the same way, and says in its formula, a note and the `threshold` description that
  the threshold is in that full unit (10 on a series published in thousands is 10
  persons). The scale words are dropped in the forms StatCan writes them ("Persons, in
  thousands", "Dollars, en milliers", "Jobs (thousands)", "Thousands of dollars",
  "Dollars x 1,000,000") and only when they name the multiplier that was applied: a unit
  whose words and multiplier disagree ("Dollars in millions" at 1,000) is left as
  published, and rates per 1,000 and index units are untouched.
- `calc_count_changes`: `threshold` now counts a move of exactly that size, as the tool's
  description and the returned formula always said ("at least"). Asking for moves of
  0.25 points or more on the policy rate (V39079) in 2024 counted the two 0.50-point
  cuts and left out the three 0.25-point ones; it now counts all five. A change of zero
  is still never counted, so the default `threshold` of 0 still means every change.
- `calc_ratio`, `calc_rank`, `calc_cagr` and `calc_count_changes`: a StatCan value marked
  "use with caution", "too unreliable to be published" or suppressed for
  confidentiality is no longer used with nothing in the result to say so. The value now
  carries StatCan's own words in a new optional `status` field (on `values_used`, and on
  each event of `calc_count_changes`), and a note, in English or French, names the places
  and periods concerned. A value is still ranked or divided as before, and a value
  StatCan does not publish stays unranked. Other statuses (not available, not
  applicable) are not flagged: such a value is a null, listed last in a ranking under the
  existing "not published, suppressed, or not yet released" note.
- `calc_rank`: when a table has no series for some members of the dimension (for example
  a province missing from a table), the note now names them, in English or French. They
  used to be left out of the ranking without a word.
- `feedback_draft_issue`: the draft no longer leaves secrets in the body and in the
  prefilled public GitHub link that it used to miss.
  - Quoted keys and values: JSON (`"token": "..."`), a Python dict, YAML and JSON inside
    a string, values with spaces or an escaped quote in them, and the `arguments`
    themselves (found by the name of the key, nested or not, even a short value or a
    number; whatever sits under a secret's name goes whole). All are removed and reported
    in `removed`.
  - Names are judged by their words, so `secret_key`, `aws_secret_access_key`,
    `private_key`, `Authorization`, `Cookie`, `session_id` and `X-Amz-Signature` are
    secrets while `max_tokens`, `password_hint`, `keyword` and `primary key` are not.
  - New shapes: `Authorization: Basic ...` and other schemes, cookie headers, private
    key blocks, `?key=` and `?sig=` in a link, `scheme://user:password@host` and
    `curl -u user:password`.
  - Text is scrubbed whole and clipped afterwards, so a secret cut by the length limit is
    removed whole, and a tool name is clipped to 200 characters before the title, the
    link and the duplicate search are built from it. The tool name is scrubbed in every
    link too: the fallback link of a long report and the duplicate search used the raw
    name.
  - Scrubbing takes time in proportion to the text: a 100,000-character tool name or
    report used to block for minutes.
  - Ordinary text is no longer mangled or reported as a removal ("the password: field is
    missing", "token: 2024-01", `token = "geography"`, `"token": null`): after a loose
    `name: value`, a plain lowercase word, a date, null, true or false is left alone.
    A value under a quoted key, in a link or in `NAME=value` is always removed.
- `tc_recalls_search`: the search lists a recall once per affected model and model year, so
  one recall appeared many times (Honda up to model year 2005: 50 entries held 5 recalls,
  one of them 20 times) while the note and `total_matched` called the entries recalls.
  The note now says "entries" (one per model and model year) and gives the number of
  distinct recalls on the page; new optional fields hold that number (`distinct_recalls`)
  and the number of distinct recalls over every matching entry (`distinct_recalls_total`,
  a lower bound when not every entry was read, as the note says). Recall numbers are
  compared without spaces or case, and a missing number is no recall. `total_matched` is
  described as a count of entries. The entries themselves are unchanged.
- `ised_spectrum_query_licences`: a full page no longer says the layer's own transfer
  limit was reached when the page is simply full. It now says more rows remain and gives
  the `offset` of the next page; only a page shorter than `limit` names the layer's
  transfer limit, as `arcgis_hub_query_feature_layer` already did.
