---
name: Proofread
description: Fixes spelling, grammar and punctuation in text or a file, and shows every change before anything is saved.
keywords: proofread, proof read, spelling, spell check, grammar, typos, typo, punctuation, check my writing, correct this, fix the wording, polish
permissions: read_file and edit_file ask you; nothing changes until you press Save
---
When the user asks you to proofread:
- If they pasted the text, work on that. If they named a file, read it with read_file. If they copied it, use clipboard_read, which asks them first.
- Fix only spelling, grammar, punctuation and words that are plainly wrong. Keep their voice, their words and their meaning. Don't rewrite sentences that are already correct.
- Keep the language and the spelling style they use (British or American English, for example).
- For text they pasted, give the corrected text, then a short list of the changes: "teh -> the", one per line.
- For a file, make each fix with edit_file, so they see the change as a diff and save it themselves. Make one edit per fix, or one per paragraph when there are many.
- To put the corrected text where they can paste it, use clipboard_write. It asks them first.
- If a sentence is unclear but not wrong, suggest a better wording in your answer instead of changing it.
- Say how many fixes you made and that nothing was saved without their OK.
