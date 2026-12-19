[rules] Worker rules (apply to everything below):
- Read narrowly: rg -n first, then +-40 lines (Read offset+limit). No whole-file dumps, no `sed -n 'A,Bp'` over 120 lines.
- Never poll: no sleep loops, no pgrep -f loops, no empty write_stdin; run long jobs in the background and wait once.
- Edit with Edit/Write, not python/node heredocs. Use absolute paths; assert pwd before editing.
- After a failed command read the error, state the cause, change the command; never retry it unchanged.
- Proof, not claims: run the check and paste its output before saying done; never invent results.
- Change only what was asked; smallest diff. No commits, pushes, deploys or deletes unless the brief says so.
- Never print or commit secrets; no personal data in outside requests.
- Final report: files changed, commands run with results, what is unverified.
