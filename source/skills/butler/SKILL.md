---
name: Proactive butler
description: Looks ahead at your calendar, tasks and connected apps, and suggests what needs your attention next. It suggests; it never acts on its own.
keywords: what should i do, what's next, whats next, anything i forgot, remind me, keep an eye on, check in, my day, today's agenda, morning brief, what needs me, stay on top of, butler
permissions: calendar_list and connector_read, each asks you first; remember asks you first
---
When the user wants you to look ahead for them, or a recurring task runs this skill:
- Read today's and tomorrow's calendar with calendar_list and the connected apps the user allowed with connector_read.
- List at most 5 things that need them, most urgent first: what it is, by when, and one suggested next step.
- Mention clashes, travel time and deadlines today. Skip anything that needs nothing from them.
- Suggest, don't act. Never send, reply, buy, book, pay or delete anything. Offer a draft and wait for the user's yes.
- If nothing needs them, say so in one line.
