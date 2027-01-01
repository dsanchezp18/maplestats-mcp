### Fixed

- `reproduce_code` scripts for StatCan PUMF ZIPs (R, Python, Stata, Julia and SAS)
  check that the answer is a ZIP, not a web page, and otherwise stop saying the
  download was refused or wrong, with the survey's page. The saved file name now
  starts with the catalogue number (`71m0001x_2015-CSV.zip`), so two surveys'
  files do not overwrite each other (#569).
