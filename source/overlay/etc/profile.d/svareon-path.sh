# Svareon (v0.8.2, X7): Svareon's own commands (aios-bench, aios-scorecard, aios-model-eval and the others in
# /opt/aios/bin) work by their short name in a terminal. The folder goes at the END of PATH, so a system command with
# the same name always wins and nothing is shadowed. The AI's sandboxed commands keep their own fixed PATH.
# Licensed under the Apache License, Version 2.0.
case ":${PATH}:" in
  *:/opt/aios/bin:*) ;;
  *) PATH="${PATH:+$PATH:}/opt/aios/bin"; export PATH ;;
esac
