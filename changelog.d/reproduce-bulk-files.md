### Changed

- `reproduce_code` refuses the `petrinex_`, `tc_cadors_`, `gac_aid_` and
  `research_awards_` tools before running them: they answer from whole bulk files,
  and running them again to record their requests would download every file anew.
  The refusal points to the file links in the result's provenance.
