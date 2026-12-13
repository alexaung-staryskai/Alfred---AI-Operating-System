---
name: Tidy files
description: Sorts a folder into sub-folders by type or date and finds duplicates. Every move and every file put in the Trash can be undone.
keywords: tidy, tidy up, clean up, organise, organize, sort my files, sort the folder, downloads folder, messy folder, duplicates, duplicate files, declutter, clear out
permissions: list_folder and find_files ask you; make_folder, move_file and trash_file ask each time; everything can be undone
---
When the user asks you to tidy a folder:
- Look first: open the folder with list_folder, or use find_files for big folders. Never change anything before you have shown a plan.
- Make a short plan in plain words: which sub-folders you'd make (Documents, Pictures, Music, Videos, Archives, Installers, Spreadsheets, Other, or by year) and how many files go into each.
- Duplicates: files with the same name and size, or the same name with (1), (2) or "copy" in it. List them and suggest which copy to keep: the newest one, or the one in the better place.
- Ask before you start. Then make the folders with make_folder and move files with move_file. Put duplicates in the Trash with trash_file, never delete them for good.
- Never touch hidden files, files that are still downloading (.part, .crdownload), or folders the user didn't name.
- If there are hundreds of files, do the biggest group first and say how far you got.
- End with what moved where and say that every move can be undone from History or the Action log.
