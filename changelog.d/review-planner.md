### Fixed

- `plan_query`: a question about national or provincial housing starts begins with
  StatCan's all-areas table (34-10-0158) and says that CMHC's portal tables for Canada
  and the provinces cover only centres of 10,000 people or more. Its CMHC calls name the
  starts category, and a French plan's CMHC calls use CMHC's French names.
- `plan_query`: Saskatchewan and Alberta oil questions each get a Petrinex call for their
  own province, and Ontario, Quebec and Alberta electricity steps, and British Columbia's
  wildfire map, stay out of plans about other provinces.
- `plan_query`: a population question about a year after 2021, or about now, begins with
  the population estimates and names the table for metropolitan areas (17-10-0148).
- `plan_query` and `check_answer` read "à Québec", "RMR de Québec" and "région de Québec"
  as Quebec City, not the province.
- `plan_query`: "fires" no longer brings Ontario municipal finances (FIR), nor
  "Trois-Rivières" and "Rivière-du-Loup" the weather tools. For a question about another
  country, the message says that `search_tools` finds the international tools.
- `cmhc_get_table_data`: `aggregate='annual'` and `'ytd'` work for Canada and the
  provinces. Results for them state which areas the table covers, and that CMHC's French
  and English portals answer the same starts request with different tables.
- `cmhc_*`: portal results carry CMHC's own data licence, which allows reuse and sale
  with its notice, instead of the website's personal-use terms. The Excel tables
  (`cmhc_dt_*`) keep the website's terms.
- `cmhc_get_table_data`: a "-" cell (no units exist) is null with the flag "-" in a table of
  rents, rates, prices or durations; it stays 0 in a table of counts. A quarterly French
  table states its period, and an unknown category says its name must be in the language
  of `lang`.
- `calc_rank` without a period ranks the latest period that most series have, so one
  suppressed place no longer moves the ranking back years.
