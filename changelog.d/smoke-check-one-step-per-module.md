### Changed

- The live check `docker.yml` runs against the hosted server after every deploy now
  makes one call per module (`scripts/smoke_test_modules.py --quick`, 51 calls), not
  the full chain of 230 steps. The full chain ran about 35 times a week and made two
  thirds of the hosted server's calls, all of them also sent on to the publishers. A
  pass takes about 5 minutes instead of 20. The weekly live run (`smoke.yml`) still
  runs every step.
