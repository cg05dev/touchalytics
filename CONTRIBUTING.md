# Contributing

## One-time setup (each clone)

```bash
git config core.hooksPath .githooks   # blocks accidental pushes to main
```

## Workflow: every change goes through a pull request

`main` only changes by merging a pull request (PR). Don't commit to `main` directly, including
through GitHub's "Add file" or edit buttons. Those create a branch and PR if you choose
"Create a new branch" in the commit dialog.

```bash
git switch main && git pull                  # start from the latest main
git switch -c feat/feature-extractor         # one branch per piece of work
# ...edit, test, commit...
git push -u origin HEAD
gh pr create --fill                          # or open the PR on GitHub
```

After the PR is merged: `git switch main && git pull && git branch -d <branch>`.

**Branch names:** `feat/…` new functionality · `fix/…` bug fix · `docs/…` · `test/…` ·
`chore/…` tooling and setup.

**Pull requests:** keep each one focused on a single piece of work. Say what changed, which
requirements it covers (e.g. `Req 4.4.4`), and how you tested it. Ask a teammate to review
before merging.

## Commits

- Write the summary line in the imperative and keep it under about 70 characters: `Add Room upload queue`.
- Reference requirement numbers from `docs/requirements-book-rev2-marked.pdf` in the body when relevant.

## Never commit

- Credentials: `google-services.json`, `firebase_service_key.json`, `.env`, keystores (Req 9.3.4)
- Swipe data or exports. These are biometric data (Req 9.4); keep them in `data/`, which is ignored.
- Trained model files (`*.pkl`, `*.joblib`)

`.gitignore` covers these. Check `git status` before committing anyway.

## Server-side protection

GitHub only enforces branch protection on private repos for GitHub Pro accounts. When the repo
owner has Pro (free via the GitHub Student Developer Pack), run `sh scripts/protect-main.sh`
to make the PR requirement mandatory on GitHub.
