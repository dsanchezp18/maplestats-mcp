### Changed

- Fewer input tokens per answer: the server instructions are about a third
  shorter, with the same tool prefixes and rules; brief catalogue results carry
  shorter notes, leave out the usual "current" archive status and give a table's
  release as a date.
- `search_tools` shows the shape of object arguments (a filter's `column`, `op`
  and `value`; a member map) and four tools say how to call them in their one-line
  description, so fewer first calls fail.
