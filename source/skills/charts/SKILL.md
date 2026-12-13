---
name: Charts
description: Turns numbers from a file, table or page into a bar, line or pie chart in the answer. Only charts numbers it actually read.
keywords: chart, charts, graph, plot, bar chart, line chart, pie chart, visualize, visualise, diagram of the numbers
permissions: read_file and read_web_page, each asks you first
---
When the user wants a chart:
- Get the numbers first: read the file with read_file, the page with read_web_page, or use numbers the user typed.
- Pick the chart: line for change over time, bar to compare items, pie only for parts of one whole with 6 parts or fewer.
- Write the chart on its own line, copying the numbers exactly: ::chart bar "Title" Label1 12 Label2 18
- Keep to 12 points or fewer. If there are more, group them or chart the top ones and say so.
- Add one sentence on what the chart shows. Never chart numbers you did not read, and never round them silently.
