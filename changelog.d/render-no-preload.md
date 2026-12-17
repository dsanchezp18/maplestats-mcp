### Changed

- Render backup: `render.yaml` sets `MAPLE_PRELOAD=0`, so the free 512 MB instance opens its
  port at once and loads each module on its first call. Preloading every module there made
  deploys fail when `/health` did not answer in time (2026-11-10 and 2026-12-12). The Azure
  endpoint still preloads.
