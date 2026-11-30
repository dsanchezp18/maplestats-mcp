### Fixed

- The shared response cache now sizes large results correctly, so its byte budget
  (`MAPLE_CACHE_MAX_MB`) and the last-good copies' budget bind on them. It counts
  the fields of slotted objects (`@dataclass(slots=True)`), which used to count as
  their bare container (a year of research awards measured 88 bytes), and it sizes
  a list, tuple or set of more than 2,000 elements from a sample of 200 times its
  length, where it used to extrapolate from the first 50,000 objects it visited and
  under-count such a year about six times (5.7 MB for 32.5 MB).
