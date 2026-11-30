### Fixed

- `plan_query` and `check_answer`: a place written after a French elided article
  ("l'Alberta", "d'Edmonton", "qu'Edmonton", with a straight or a curly apostrophe), in
  its official hyphenated name ("Terre-Neuve-et-Labrador", "Colombie-Britannique", also
  typed with spaces, a non-breaking hyphen or an en dash) or as a dotted abbreviation
  ("C.-B.", "T.-N.-L.", "Î.-P.-É.", "N.-B.", "N.-É.", "T.N.-O.") was not recognised, so
  "Quel est le taux de chômage de l'Alberta?" got no place and lost the province's tools.
  Each now plans for its place. "N.-E." (nord-est) is not Nova Scotia, and "Delta variant"
  and "Kingston upon Hull" are not Canadian cities.
- `check_answer`: a city asked with its province written as a dotted French code or in
  parentheses ("Victoria, C.-B.", "Halifax, N.-É.", "Victoria (BC)") is a question about
  the city, as "Victoria, BC" already was, so a province-wide figure no longer passes for it.
- `plan_query`: "North American" (as in the North American Industry Classification System,
  also written "North-American" or "nord américain") is no longer taken for a foreign place,
  so that question is no longer declared out of scope in English while it planned normally
  in French. "American" alone still is.
- `plan_query`: job vacancies, job openings and job losses ("postes vacants", "offres
  d'emploi", "pertes d'emploi") plan as labour questions; "vacancy" only meant rental
  vacancy for them before, and "job openings in Ontario" planned no topic at all. A vacancy
  question now starts with the Job Vacancy and Wage Survey tables, not the Labour Force
  Survey. A bare "home" ("work from home", "home care workers", nursing homes) no longer
  plans as housing, while home prices, home sales, new homes and homeowners still do; home
  care, long-term care, nursing homes and retirement homes ("soins à domicile", "soins de
  longue durée", "CHSLD") plan as health.
- `plan_query`: the words of a phrase match whether the question joins them with a space or a
  hyphen ("work-from-home", "job-vacancy rate", "long term care").
- `plan_query`: a French question now gets the topics its English twin gets. A topic term
  matched a plural on its last word only, so French terms whose first word or adjective
  changes in the plural ("tremblements de terre", "conseils tribaux", "conseillers
  municipaux", "étudiants internationaux") never matched; every word may be plural now,
  including "-al" to "-aux" and "-eau" to "-eaux". French terms were added for retail
  sales, weekly earnings, international students and government spending.
- `plan_query`: the Nunavut and lobbying-registry steps told the model to pass `q=` to
  `ckan_search_datasets`, which takes `query`; the steps now say `query=`, in English and
  French.
