# Versioning Strategy

This project uses [Semantic Versioning](https://semver.org/) (SemVer).

## Version Format

```
MAJOR.MINOR.PATCH
```

## When to Increment

| Change Type | Increment | Examples |
|-------------|-----------|----------|
| **MAJOR** | Breaking API changes | Removing endpoints, renaming fields, changing response shapes |
| **MINOR** | New features (backwards-compatible) | New endpoints, new DNSPs, new response fields |
| **PATCH** | Bug fixes, docs, infra | Fix calculations, update docs, CI changes |

## Single Source of Truth

The version lives in one place: the `VERSION` file at the repo root.

All other references read from it:
- `pyproject.toml`. Uses hatchling's `version` directive.
- `app/config.py`. Reads the `VERSION` file at import time.
- `/api/v2/health`. Returns the same version.
- `docs/spec/openapi.yaml`. Its `info.version` is set by hand, and a test holds it to `VERSION`.

## Release Process

Each release is a GitHub milestone `dev/X.Y.Z` worked on its own release branch of the
same name.

1. Cut `dev/X.Y.Z` from `main` at the previous release's merge commit.
2. Commit work directly to `dev/X.Y.Z`. Pushes to it run no CI. CI runs on the pull request
   into `main` (`ci.yml`: `test` and `deploy-check`) and again on the merge to `main` (`deploy.yml`).
3. On the release branch, set `VERSION` to `X.Y.Z` and add the `X.Y.Z` section to
   `CHANGELOG.md`. The maintainer approves the release notes before they are pushed.
4. Close the milestone's issues and the milestone.
5. Merge `dev/X.Y.Z` into `main` with one pull request. The push to `main` tests, deploys and
   checks that `/api/v2/health` reports `VERSION`.
6. Tag the merge commit and push the tag:
   ```bash
   git tag -a X.Y.Z <merge-commit> -m "dev/X.Y.Z: <capability>"
   git push origin X.Y.Z
   ```
7. Publish a GitHub Release on the tag, named for the tag, with the approved
   `CHANGELOG.md` section as its body.
8. Cut the next release branch from `main` at that merge commit.

Tags have no `v` prefix (`0.6.1`, `0.7.0`). Tags mark releases for rollback; `deploy.yml`
deploys on every push to `main` and is not tag-gated.

## API Versions

A breaking change to a served API is a new path, `/api/v3` after `/api/v2`. The version before it is
deprecated with a switch-off date. A new field, tariff or enum value is not a breaking
change, and can arrive in any minor release. Removing or renaming one is. `/api/v1` will be switched
off on 30 January 2027, in `0.16.0`.

## Pre-1.0 Convention

While the version is `0.x`:
- A MINOR release can add a new API version and switch off an old one, after notice. It does not
  break a version that is still being served
- Once the API contract is stable and documented, tag `1.0.0`

## Current Version

See `VERSION` file.
