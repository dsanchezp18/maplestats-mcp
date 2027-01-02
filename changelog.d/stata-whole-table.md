### Changed

- Stata 0.6.18: `maplestats table` with a number, an option such as `clear`, `from()` or `frame()`,
  and no member loads the whole table, as `maplestats download` does. It stopped and asked for
  members, or loaded the total. Options that need single series (`merge`, `append`, `names()`,
  `wide`, `long`, `frequency()`) stop and say so.
- When some members are typed and others are missing, the error lists every missing dimension and
  ends with full commands to click. The listing of a table says what each dimension takes when left
  out. The size of a file is shown before its download.
- Stata dialog box: a choice for Statistics Canada tables, and buttons to find data and to show the
  options of a table or tool.
