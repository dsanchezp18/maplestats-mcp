### Fixed

- `plan_query`: everyday French questions open the topic their English form does: house
  prices, gasoline, water levels, gold production, budget deficits, research and
  development, fish catches, manufacturing sales, road deaths, seniors' residences, nurses.
- `plan_query`: "export", "import", "HS code", "import duty", "job" and "salary" reach the
  trade, customs tariff and wage tools; only some plural forms did.
- `plan_query`: questions about provincial pay lists get the `salary_*` tools for Ontario and
  Alberta as well as British Columbia, with each list's threshold. A topic with no step for
  the place named is no longer returned empty; the general search steps are given instead.
- `plan_query`: pay questions that name one of those provinces, deputy ministers' included, begin
  with its pay list, not with federal spending or Job Bank wages.
- `plan_query`: questions about vehicle sales or registrations and road deaths begin with the
  Statistics Canada tables, not with recalls and bus stops.
- `plan_query` with `lang='fr'`: every ready-made call asks the tool for French, and
  the search words it suggests are French where the tool reads one language.
- `search_tools` and the website's search: "how many" and "how much" no longer rank tools;
  "us" (the pronoun) and the French "eu" are no longer read as the United States and the
  European Union; Alberta, Ontario and Quebec electricity tools rank lower for another
  province's question.

### Changed

- `plan_query`: new topics for births, deaths, marriages and divorces; education; poverty;
  and tourism, each naming its main Statistics Canada tables. "How many people live in",
  "murder" and government debt also open a topic. The general guidance is shorter.
- `search_tools` ranks plain-language queries faster: tool descriptions are read for table
  and vector numbers only when the query holds one.
