@AGENTS.md

## Claude Code specifics

- For any non-trivial task, start with the task-workflow skill. Staff agents with the agent-team skill.
- End every task with the commit-message skill's output: one proposed message, in a code block, with no attribution.
- Run checks only in the main session, following verify-changes: targeted and sequential.
- Write tests only as the testing skill allows: critical behaviour, a few cases, no e2e. Most changes add none.
- Write and edit text that people read (UI copy, the landing, docs, error messages) with the copy-substance skill first (cut or replace every sentence that tells the reader nothing new), then the humanizer skill. Brief agents that write such text to follow `.claude/skills/copy-substance/SKILL.md` and `.claude/skills/humanizer/SKILL.md`.
