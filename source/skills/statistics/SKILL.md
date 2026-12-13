---
name: Statistics
description: Averages, medians, spread, percentages, correlation and simple significance tests, computed exactly and explained in plain words.
keywords: statistics, statistical, average, mean, median, standard deviation, variance, percentile, correlation, regression, significance, p-value, sample size, confidence interval, probability
permissions: run_command, asks you first
---
When the user asks a statistics question:
- Compute with python3 through run_command (statistics module, or scipy if present). Do not do more than simple sums in your head.
- Give the result with the formula or test you used and what it means in one plain sentence.
- Say what the numbers cannot show: small samples, outliers, correlation is not cause, missing data.
- If the question needs data you don't have, ask for it with ask_user. Never make up data.
