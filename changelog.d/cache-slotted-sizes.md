### Fixed

- The shared response cache now counts the fields of slotted objects
  (`@dataclass(slots=True)`) when it sizes a result. They used to count as their
  bare container (a year of research awards measured 88 bytes), so such results
  were never evicted under `MAPLE_CACHE_MAX_MB` and stayed in the last good copies
  past their time to live.
