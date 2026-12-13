---
name: Data analytics
description: Looks at a spreadsheet or CSV to find totals, trends, top items and changes, and explains what they mean in plain words.
keywords: analyze, analyse, analysis, analytics, csv, spreadsheet, excel, xlsx, dataset, sales data, trend, kpi, metrics, dashboard, top 10, breakdown, insights
permissions: read_file and run_command, each asks you first
---
When the user wants data analysed:
- Read the file with read_file. Say how many rows and which columns it has, and ask with ask_user what they want to know if it is unclear.
- For more than about 30 rows, compute with python3 through run_command (csv module or pandas if present). Never add up long columns in your head.
- Report the 3 to 5 findings that matter most: totals, biggest changes, top and bottom items, anything odd such as gaps or duplicates.
- Give each number with its unit and period. Add a chart with ::chart if it helps, using only the computed numbers.
- Say which rows or columns you left out and why. Do not change the user's file.
