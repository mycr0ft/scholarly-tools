# Releasing

One-time PyPI setup, then a two-command release. No API tokens are stored in
this repository or in GitHub secrets: publishing uses OIDC trusted publishing,
and the upload credential PyPI hands back is valid for minutes.

## One-time: register the trusted publisher on PyPI

The account holding the `scholarly-tools` name must do this, in the browser.
Nothing here is CLI-settable, and it cannot be done by CI.

1. Sign in at <https://pypi.org>.
2. Open <https://pypi.org/manage/account/publishing/> ("Publishing").
3. Under **Add a new pending publisher**, fill in exactly:

   | Field | Value |
   |-------|-------|
   | PyPI Project Name | `scholarly-tools` |
   | Owner | `mycr0ft` |
   | Repository name | `scholarly-tools` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

4. Save. The first successful upload from that workflow claims the name, with no
   token and no `twine`.

`release.yml` is the workflow **filename**, not a path. The environment name must
be `pypi` because the job declares `environment: pypi`. A blank environment
field means "no constraint" and would still accept the token, but filling it in
is what lets PyPI and GitHub bind the deployment.

The repository already has the `pypi` environment (`gh api repos/mycr0ft/scholarly-tools/environments`).
Optionally protect it: repo → Settings → Environments → `pypi` → add required
reviewers, so no publish happens without a human click.

## Every release

The version lives in three places and all three must agree, or the workflow's
gate stops before building:

- `pyproject.toml` → `[project] version`
- `src/scholarly_tools/__init__.py` → `__version__`
- the git tag `vX.Y.Z`

```bash
# 1. bump + changelog, stage everything (not a hand-picked file list, or
#    pyproject will be left behind and PyPI will reject a rebuild later)
$EDITOR pyproject.toml src/scholarly_tools/__init__.py CHANGELOG.md
git add -A && git commit -m "release: vX.Y.Z"

# 2. tag and push to the GitHub remote by name; `origin` is the local bare repo
git tag -a vX.Y.Z -m "vX.Y.Z: <summary>"
git push github main vX.Y.Z
git ls-remote --tags github | grep vX.Y.Z   # confirm before releasing

# 3. publishing fires on release published, not on tag push
gh release create vX.Y.Z --verify-tag --generate-notes
```

`gh release create --target <sha>` returns 422; tag first, then create the
release with `--verify-tag`.

Then watch the run that this release actually started, and verify PyPI itself
rather than trusting a green checkmark:

```bash
gh run list --workflow release.yml --limit 3        # match by timestamp, not --limit 1
gh run watch <id>
curl -s https://pypi.org/pypi/scholarly-tools/json | jq '.info.version, .urls[].filename'
```

## Recovering a failed publish

`workflow_dispatch` re-runs the same build from `HEAD`:

```bash
gh workflow run release.yml
```

Dispatch builds the branch, not the tag, so confirm `HEAD`'s version is the one
you intend to ship and has not moved past it. Re-running is only safe while the
version and the bytes are unchanged: byte-identical files are discarded as
duplicates (the run still goes green), and a *different* build under the same
version is rejected by PyPI.

## Failure modes worth recognising

| Error | Meaning |
|-------|---------|
| `invalid-publisher: valid token, but no corresponding publisher` | PyPI has no trusted publisher for this project. The build succeeded; nothing was uploaded. Do the one-time step above. |
| `File already exists` | That version is already on PyPI. Bump the version; never try to overwrite. |
| `tag X != pyproject Y` | The version bump was not in the tagged commit. Fix the commit, re-tag. |
| `publish` green but `gh release upload` red | The job needs `contents: write` as well as `id-token: write`. |

A brand-new project name cannot be claimed by a manual `twine upload` under
trusted publishing; use the pending-publisher form, which claims the name on the
first successful upload from the workflow.

The simple index (<https://pypi.org/simple/scholarly-tools/>) can lag the JSON
API by about a minute after a successful publish. If `uv pip install
scholarly-tools==X.Y.Z` misses a version that the JSON API already lists, retry
with `--refresh` before assuming the publish failed.
