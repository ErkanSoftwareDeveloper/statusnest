# Commit conventions

Commits follow [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): description`. The scope is optional.

| Type | Use for |
|---|---|
| feat | new behaviour or content |
| fix | a corrected defect |
| docs | documentation and comments only |
| refactor | restructuring without behaviour change |
| perf | performance |
| test | tests only |
| build | dependencies and packaging |
| ci | workflows |
| style | formatting only |
| chore | other maintenance |

- Use a lowercase type, the imperative mood and at most 72 characters.
- Say what changed: `fix(auth): reject duplicate usernames`, not `update main.py`.
- Keep one coherent change per commit. Fold follow-up fixes in before pushing.
- Never commit secrets, caches or installed dependencies.
- Do not rewrite `main` after it is pushed.

## Setup

Run once per clone to enable the template and the local check:

```sh
git config core.hooksPath .github/hooks
git config commit.template .github/commit-template.txt
```

Pull requests run the same check in GitHub Actions. Commits made directly on `main` in the web editor are not checked.
