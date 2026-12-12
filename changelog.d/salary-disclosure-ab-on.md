### Added

- Salary disclosures for Alberta and Ontario: the `salary_` tools take
  `jurisdiction="ab"` and `"on"` beside `"bc"`.
  - Alberta (`"ab"`): the Government of Alberta's own employees above its
    yearly threshold ($133,813 for 2025), calendar years 2019 on, from the one
    salary and severance CSV on Open Alberta (Open Government Licence -
    Alberta). Rows carry ministry, position title and class, base salary,
    benefits and severance, and no names, so a name filter or name sort is
    refused. `salary_list_disclosures` gives each year's threshold.
  - Ontario (`"on"`): the Public Sector Salary Disclosure ("sunshine list"),
    everyone paid $100,000 or more by a public sector employer, 2021 on (about
    400,000 rows a year). The yearly files are over the module's 20 MB cap, so
    MapleStats queries the search service behind ontario.ca's own table:
    searches, counts, totals and salary bands are computed there, and medians
    are that service's percentile estimate. Name sorts, `inferred_category` and
    paging past 10,000 rows are refused. Each result is flagged `not_allowed`
    for commercial use: the lists are © King's Printer for Ontario,
    non-commercial reproduction only.
  - New optional `employer` filter on `salary_search` and `salary_summarize`
    (Ontario employer, Alberta ministry) and `group_by="sector"` or
    `"fiscal_year_and_sector"` (Ontario sector, Alberta ministry). Rows gain
    `employer`, `sector`, `position_class`, `benefits` and `severance` where the
    province publishes them; British Columbia's results are unchanged.
- Website: Payroll Explorer has an Alberta and Ontario section (people listed,
  total and median pay, the top salary's title and employer, by sector or
  ministry and by year), and its employee search can switch province.
