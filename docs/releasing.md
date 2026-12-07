# Releasing

Every package is versioned and published on its own, under the Apache-2.0
licence. Publishing uses PyPI trusted publishing: GitHub proves the workflow's
identity to PyPI with OIDC, so no API token is stored anywhere.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and on pull requests.

| Job | Runs |
|---|---|
| `test (3.12, 3.13, 3.14)` | ruff, mypy (strict, every package), `resource-engine check`, `docs validate --strict`, the example docs regenerated with no diff, `pytest -m "not emulator"` |
| `build` | Every wheel and sdist, then `twine check --strict` (licence, README, URLs) |
| `emulators` | The compose stack (AWS Emulator, Pub/Sub, Garage, RabbitMQ, Keycloak, OPA, OpenFGA, PostgreSQL), then `pytest -m emulator` |

**Security:** the `audit` job runs `pip-audit` on every locked dependency.
CI's own tools (`pip-audit`, `twine`) come from the lock too, by hash: the
`release` dependency group, run with `uv run --only-group release`. Actions
are pinned by commit and the emulator image built here by digest.
CodeQL (`codeql.yml`) and the OpenSSF Scorecard (`scorecard.yml`) run on
pushes and weekly, and report to the Security tab. Dependabot opens weekly
pull requests for the lock file and the actions. Releases carry a build
provenance attestation: `gh attestation verify <wheel> --repo
EloiSans/python-resource-engine`.

<a id="sbom"></a>**SBOM:** each release also has a CycloneDX SBOM of the
package and the dependencies `uv.lock` resolves for it, every extra
included (`uv export --format cyclonedx1.5`). It is the release run's `release-sbom`
artifact and a signed attestation on the wheel and sdist: `gh attestation
verify <wheel> --repo EloiSans/python-resource-engine --predicate-type
https://cyclonedx.org/bom`.

<a id="coverage"></a>**Coverage:** the 3.13 test job and the emulator job measure
branch coverage; the `coverage` job combines them and fails under 90% for
every package together, or 93% for the core tier. Its summary shows the
numbers, and the HTML report is an artifact. Raise a floor when coverage goes
up; never lower it. The same numbers feed
[python-coverage-comment-action](https://github.com/py-cov-action/python-coverage-comment-action),
with no outside service or account. On a pull request the job writes a
comment with the coverage of the changed lines, and the `Coverage comment`
workflow (`coverage-comment.yml`) posts it, forks included. After each run
on `main` that workflow saves the badge and an HTML report on the
`python-coverage-comment-action-data` branch; don't protect that branch. CI
itself only reads; only that workflow writes, and it never checks out a pull
request's code.

**Emulator failures:** the emulator job sets `RESOURCE_ENGINE_REQUIRE_EMULATORS=1`.
A service that didn't start makes the run fail, instead of its tests being
skipped. Locally, emulator tests still skip when a service is down.

## Publishing a package

1. **Bump the version** in the package's `pyproject.toml`. Versions follow
   [PEP 440](https://peps.python.org/pep-0440/): `0.2.0`, `0.2.0rc1`,
   `0.2.0.dev1`. In the package's `CHANGELOG.md`, rename "Unreleased" to the
   version and its date, and start a new empty "Unreleased". In
   `resource_engine_devtools/upgrade/rules.py`, set the version of the
   package's unreleased rules (`version=UNRELEASED`) to it, so
   [`resource-engine upgrade`](upgrading.md) shows them to those upgrading.
2. **Commit and push** to `main`.
3. **Tag and push the tag:**

   ```bash
   git tag resource-engine-opa/v0.2.0
   git push origin resource-engine-opa/v0.2.0
   ```

   Releasing several packages, push each tag with its own `git push`. GitHub
   starts no workflow when one push carries more than three tags, so a single
   push of four tags releases nothing:

   ```bash
   for tag in resource-engine/v0.2.0 resource-engine-fastapi/v0.2.0; do
     git tag "$tag" && git push origin "refs/tags/$tag"
   done
   ```

`.github/workflows/release.yml` then:

1. runs the whole CI;
2. resolves the tag with `scripts/release_target.py`, which fails if the tag's
   version differs from `pyproject.toml`;
3. builds only that package and checks it;
4. publishes it from the `pypi` environment;
5. creates a GitHub release for the tag with the wheel, the sdist, the SBOM
   and the signed provenance: the Sigstore bundle (`.sigstore.json`) and its
   DSSE envelope (`.intoto.jsonl`, the SLSA convention).

Tags are `<distribution>/v<version>`, one per package and version.

## One-time setup

**On PyPI**, for each package, add a *pending publisher* (Account → Publishing)
before its first release:

| Field | Value |
|---|---|
| PyPI project name | the distribution, e.g. `resource-engine-opa` |
| Owner / repository | `EloiSans` / `python-resource-engine` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

**On GitHub**, create the environment `pypi` (Settings → Environments). Add
yourself as a required reviewer if every release should wait for an approval.

PyPI keeps one pending publisher with these settings at a time. Add the next
package's only after the previous one is published: its pending publisher
then becomes a normal one, attached to that project.

Until a package has a publisher, its release fails at the last step: nothing
is uploaded, and the built files stay attached to the run. Add the publisher,
then "Re-run failed jobs" on that run.

The publish job uploads only the tagged package's wheel and sdist, and fails
if the release artifact holds anything else.

## Versions between packages

Packages depend on each other with ranges, such as
`resource-engine>=0.1.0,<0.2`. While the core is 0.x, a minor version can
break adapters. So when the core moves to 0.2, bump the ranges of every
package that works with it in the same change, and release them after the
core. `scripts/test_packages.py` checks that every dependency between our
packages has a range, and that every package carries the licence and its
metadata.

Inside the workspace, `[tool.uv.sources]` resolves the packages to their local
folders, whatever the ranges say.
