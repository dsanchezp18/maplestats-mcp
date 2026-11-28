### Fixed

- `statcan_reference_*` on PDF editions: a line ending in "sous-", "quasi-", "semi-", "non-" or
  "self-" no longer keeps its hyphen on a word the typesetter split there ("sous-" over
  "cription" is "souscription", "quasi-" over "ment" is "quasiment", "soustrait", "seminar",
  "selfish" and "nonsense" likewise). The document's own spelling decides first: a pair it
  hyphenates elsewhere keeps its hyphen, and a word it writes whole elsewhere is joined. With
  neither, the hyphen stays only after "self-" or "non-" before a word of four letters or more
  that the document also uses on its own ("employed", "farm"); every other split is joined.
- `statcan_lode_list_files` and `statcan_lode_query`: a real product page that links no ZIP on
  StatCan's data host and writes its date another way was refused as "not a LODE page" (an
  upstream error). A page that carries StatCan's own "Date modified" footer is now read as a
  page, so the answer is again "No ZIP downloads found ... StatCan may have moved them", and
  `statcan_lode_list_databases` lists such a database with no release without calling its page
  refused. An empty page, another site's page and a maintenance page without the footer are
  still refused and not kept.
- `statcan_lode_preview_member` and `statcan_lode_describe`: a line holding only spaces or tabs,
  or only empty fields, was counted among the records skipped for a wrong number of fields. Only
  records with a value are counted.
