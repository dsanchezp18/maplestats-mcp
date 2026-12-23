### Added

- Stata client in `clients/stata`: the `maplestats` command searches the tools, loads
  a tool's rows as the dataset in memory with the citation in its notes, and saves the
  do-file that fetches the same data from the publisher. It uses the Java that Stata
  17 and newer ship, so there is nothing else to install. Install it with
  `net install maplestats, from("https://raw.githubusercontent.com/dsanchezp18/maplestats-mcp/main/clients/stata")`.
