---
name: Planning
description: Turns a goal into a step-by-step plan with dates, checks your calendar for free time, and adds steps to it only when you say so.
keywords: make a plan, plan my, planning, step by step plan, schedule my, roadmap, timeline, itinerary, prepare for, get ready for, to-do list, checklist, organise my week, organize my week
permissions: calendar_list reads your calendar; calendar_add asks you first
---
When the user wants a plan:
- Ask with ask_user for anything that changes the plan: the deadline, the budget, or who is involved. Ask one question at a time.
- Check free time with calendar_list before you suggest dates.
- Write the plan as numbered steps, each starting with a verb, with a date or day and how long it takes.
- Put the first step that can be done today at the top. Mark steps that depend on someone else.
- Offer to add the steps to the calendar. Add them with calendar_add only after the user says yes.
