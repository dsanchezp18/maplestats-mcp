### Changed

- R, Python and Julia clients: `maple_search` and `ms.search` use `data_search`
  and search every source by default (before: StatCan tables). Rows carry the
  tool and arguments that fetch them, `maple_query`/`ms.query` take a row, and
  sources that did not answer are reported. The server's columns of the old
  search (such as `archived` or `cube_start_date`) are gone.
