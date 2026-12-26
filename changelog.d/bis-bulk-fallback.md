### Fixed

- `bis_get_series`, `bis_compare_countries`, `bis_describe_dataset` and
  `bis_list_datasets` keep working while the BIS statistics API is down, as it
  was in late December 2026. They then read the BIS's bulk download file for
  the dataset (the same series, up to 15 MB zipped), say so in the answer and
  give the day the file was written. The largest banking and debt securities
  files are not read; the error gives their download link.
