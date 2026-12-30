# Submitting maplestats to CRAN: steps for the owner

Not part of the package (listed in `.Rbuildignore`).

1. Merge the branch and confirm `dsanchezp998@gmail.com` is the address to
   publish. CRAN mails its confirmation there and lists it publicly.
2. Confirm that the MIT licence holder in `LICENSE` and the name in
   `DESCRIPTION` (no accents) are as you want them.
3. Check the package on win-builder, which emails the maintainer:
   `devtools::check_win_devel()` and `devtools::check_win_release()`, or upload
   the tarball at <https://win-builder.r-project.org/>. macOS:
   <https://mac.r-project.org/macbuilder/submit.html>. Add the results to the
   test environments in `cran-comments.md`.
4. Build from `clients/r`: `R CMD build .`
5. Run `R CMD check --as-cran maplestats_0.1.1.tar.gz`.
6. Upload the tarball at <https://cran.r-project.org/submit.html>, with the
   text of `cran-comments.md` in the comments box.
7. Open the confirmation email and click its link. Without this the submission
   does not enter the queue.
8. Answer CRAN's reviewer if they write. For a resubmission, raise the version
   and say in `cran-comments.md` what changed.

After acceptance: tag the release and change the README's install line to
`install.packages("maplestats")`.
