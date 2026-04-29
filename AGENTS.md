# AGENTS.md

## Git & Delivery Policy

- Work only on `main`.
- Do not create or switch branches.
- Do not use pull request workflows.
- Allowed flow is only:
  1. Local edits
  2. Local verification
  3. `git commit`
  4. `git push origin main`
- Final desired outcome for completed work is a direct push to `origin/main`.
- Before every push, verify you are in the authorized workspace and on the expected branch (`main`).
- When working from GitHub issues, before push re-check issue state to confirm it is still open and not already fixed or overlapped.

## Vercel Restriction Policy

If the project requires Vercel:

- Do not run Vercel deploy/release commands at all.
- Explicitly forbidden commands include: `vercel`, `vc`, `vercel deploy`, `vercel --prod`, and equivalent deploy/release flows via CLI, MCP, API, or automation.
- If a request implies deploy actions, stop at code changes plus GitHub push. No Vercel operation should be executed.