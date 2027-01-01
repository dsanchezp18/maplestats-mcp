### Fixed

- Stata 0.6.10: `maplestats download` dates quarterly tables as quarters (`%tq`), not as months
  or days, so `tsset`, `L.`, `deflate` and `merge` work with them. `tsset` on periods that stay
  text, such as fiscal years, says so. French help: corrected download examples and notes, and
  the `status` variable of a French download is labelled "Statut".
