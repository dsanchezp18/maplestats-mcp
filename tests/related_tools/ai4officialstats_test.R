# Does AI4OfficialStats 0.2.0 catch a wrong month and a wrong series?
#
# Data: Statistics Canada, Table 14-10-0287-01, Canada, 2025, seasonally
# adjusted. Vectors v2062815 (15 years and over) and v2062842 (15 to 24).
# Values read on 2026-12-28; the series is revised every year.
# The official values are supplied through `evidence`, so nothing is downloaded.

library(AI4OfficialStats)

# Setup -----------------------------------------------------------------------

overall <- c(6.7, 6.6, 6.8, 6.9, 7.0, 6.9, 6.9, 7.1, 7.1, 6.9, 6.6, 6.8)
youth <- c(13.7, 13.1, 13.9, 14.2, 14.2, 14.2, 14.5, 14.3, 14.6, 14.0, 12.8, 13.3)
period <- sprintf("2025-%02d", 1:12)
month_label <- paste(month.name, 2025)

official <- function(value, indicator, time) {
  data.frame(value = value, indicator = indicator, country = "Canada",
             time = time, unit = "percent", source = "Statistics Canada")
}

check <- function(text, evidence) verify_claim(text, evidence = evidence)$status

# 1. Sentence checker: the month ----------------------------------------------

# Every true monthly figure should be SUPPORTED. Every figure from another
# month, when its value differs, should be a MISMATCH.
true_text <- sprintf("Canada's unemployment rate was %.1f percent in %s.",
                     overall, month_label)

pairs <- expand.grid(claimed = 1:12, taken_from = 1:12)
pairs <- pairs[overall[pairs$claimed] != overall[pairs$taken_from], ]
wrong_text <- sprintf("Canada's unemployment rate was %.1f percent in %s.",
                      overall[pairs$taken_from], month_label[pairs$claimed])

for (order in c("January first", "December first")) {
  rows <- if (order == "January first") 1:12 else 12:1
  evidence <- official(overall[rows], "unemployment rate", period[rows])
  cat("\nMonth test,", order, "\n")
  cat("True figures:\n")
  print(table(sapply(true_text, check, evidence = evidence)))
  cat("Figures from another month:\n")
  print(table(sapply(wrong_text, check, evidence = evidence)))
}

# 2. Sentence checker: the series ---------------------------------------------

# The evidence holds both rates. The overall rate is not the youth rate.
youth_text <- "Canada's youth unemployment rate was %.1f percent in 2025."

series <- sapply(1:12, function(m) {
  evidence <- rbind(official(overall[m], "unemployment rate", "2025"),
                    official(youth[m], "youth unemployment rate", "2025"))
  c(true_youth_rate = check(sprintf(youth_text, youth[m]), evidence),
    overall_rate_as_youth = check(sprintf(youth_text, overall[m]), evidence))
})
cat("\nSeries test\n")
print(apply(series, 1, function(x) paste(names(table(x)), table(x))))

# 3. Structured mode ----------------------------------------------------------

# Here the user supplies the official figure and the claim, field by field.
structured <- sapply(1:12, function(m) {
  reference <- stat_reference(value = overall[m], indicator = "unemployment rate",
                              geo = "Canada", time = period[m], unit = "percent",
                              source = "Statistics Canada")
  audit <- function(value, time, indicator) {
    claim <- stat_claim(value = value, indicator = indicator, geo = "Canada",
                        time = time, unit = "percent", source = "Statistics Canada")
    audit_stat_ai(reference, claim)$certification
  }
  c(true_figure = audit(overall[m], period[m], "unemployment rate"),
    another_month = audit(overall[m], period[m %% 12 + 1], "unemployment rate"),
    another_series = audit(youth[m], period[m], "youth unemployment rate"))
})
cat("\nStructured mode\n")
print(apply(structured, 1, function(x) paste(names(table(x)), table(x))))
