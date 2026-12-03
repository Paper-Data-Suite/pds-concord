# Current Concord installation and verification

This guide applies to main-branch development following #153, not the
immutable v0.3.4 release. The released dependency range is also
`pds-core>=0.6.6,<0.7`, but the active verifier admits only these exact
official wheels.

| Core | Official wheel SHA-256 |
| --- | --- |
| 0.6.6 | `d6d21e426092b0329bcfd69b6fbee44c345edc46794a914d847d5ea73a2b7301` |
| 0.6.7 | `f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd` |

Download the three artifacts listed in the [README](../../README.md)
to your Downloads directory (or adjust the paths below). Use a clean
checkout and a new virtual environment. Never qualify against a real
student-data workspace.

## Windows PowerShell — current source, Core 0.6.7

From the repository root, with Python 3.11 available through the launcher:

```powershell
$ErrorActionPreference = "Stop"
py -3.11 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
$python = ".\.venv\Scripts\python.exe"
$downloads = Join-Path $HOME "Downloads"
$core = Join-Path $downloads "pds_core-0.6.7-py3-none-any.whl"
$legacy = Join-Path $downloads "pds_core-0.6.6-py3-none-any.whl"
$env:PDS_CORE_GROUPING_FIXTURES = Join-Path $downloads "pds-core-0.6.1-grouping-signal-fixtures.zip"
& $python scripts/verify_core_wheel.py $core
if ($LASTEXITCODE -ne 0) { throw "Core verification failed" }
& $python scripts/verify_core_wheel.py $legacy
if ($LASTEXITCODE -ne 0) { throw "Legacy Core verification failed" }
& $python scripts/verify_core_grouping_fixtures.py $env:PDS_CORE_GROUPING_FIXTURES
if ($LASTEXITCODE -ne 0) { throw "Fixture verification failed" }
& $python -m pip install $core
if ($LASTEXITCODE -ne 0) { throw "Core installation failed" }
& $python -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "Concord installation failed" }
& $python scripts/verify_core_wheel.py $core --installed
if ($LASTEXITCODE -ne 0) { throw "Installed Core verification failed" }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
```

Complete qualification from the same checkout and environment:

```powershell
& $python scripts/validate_repository.py --core-wheel $core --legacy-core-wheel $legacy
if ($LASTEXITCODE -ne 0) { throw "Validation failed" }
```

Equivalent wrapper (run instead of the preceding complete command):

```powershell
.\run_tests.ps1 -CoreWheel $core -LegacyCoreWheel $legacy
```

Use a fresh separate environment for the Core 0.6.6 baseline (do not
downgrade the primary environment). Repeat setup with the 0.6.6 wheel
as `$core`; the complete validator accepts `--core-wheel $core` alone
when that wheel is 0.6.6. The wrapper likewise accepts `-CoreWheel $core`.
The optional cache-reuse flag affects speed, not coverage.

## Ubuntu — current source

With Python 3.11 or another tested Python available as python3:

```bash
set -eu
python3 -m venv .venv
python=.venv/bin/python
core="$HOME/Downloads/pds_core-0.6.7-py3-none-any.whl"
legacy="$HOME/Downloads/pds_core-0.6.6-py3-none-any.whl"
export PDS_CORE_GROUPING_FIXTURES="$HOME/Downloads/pds-core-0.6.1-grouping-signal-fixtures.zip"
"$python" scripts/verify_core_wheel.py "$core"
"$python" scripts/verify_core_wheel.py "$legacy"
"$python" scripts/verify_core_grouping_fixtures.py "$PDS_CORE_GROUPING_FIXTURES"
"$python" -m pip install "$core"
"$python" -m pip install -e ".[dev]"
"$python" scripts/verify_core_wheel.py "$core" --installed
"$python" -m pip check
"$python" scripts/validate_repository.py --core-wheel "$core" --legacy-core-wheel "$legacy"
```

For the 0.6.6 baseline, use a separate clean checkout/environment, set
`core` to the 0.6.6 wheel, and omit the legacy argument from the validator.
Do not use dirty-source acceptance for release claims.

## Authenticate the published Concord v0.3.4 artifacts

This procedure verifies the immutable published assets, not a new main-branch
build. Download the wheel, sdist and SHA256SUMS.txt from the
[official release](https://github.com/Paper-Data-Suite/pds-concord/releases/tag/v0.3.4)
into a fresh directory. Compare their SHA-256 digests to the recorded release
asset identities:

| Filename | SHA-256 |
| --- | --- |
| pds_concord-0.3.4-py3-none-any.whl | `35fbebf4338420c83047f0cb4a09d06b22bb493abf4d67e6082e59ae4fc35b23` |
| pds_concord-0.3.4.tar.gz | `337b62e9f284ec1a54ad86116aa654c18591318e55637128297a80135208b95f` |
| SHA256SUMS.txt | `ee1adc3eb8c282ce04aaf9bcb7f2574420c84d246191713c0dfdcbb6b9392d28` |

Also confirm the two package hashes agree with the downloaded checksum file.
On Windows, use Get-FileHash -Algorithm SHA256; on Ubuntu, use sha256sum
and sha256sum -c SHA256SUMS.txt from that directory. A digest mismatch is
a hard stop. These checks authenticate published bytes, not classroom
behavior or the current development package.

## Qualification boundaries

The complete validator runs source, static, documentation, build, package,
artifact and isolated installed-wheel checks. On Core 0.6.7, historical
smokes still use the authenticated legacy wheel. The CI matrix has 16
Ubuntu/Windows × Python 3.11–3.14 × Core lanes, four complete and twelve
compatibility lanes. Neither CI nor synthetic workspaces establishes
physical classroom acceptance. The version string of a local wheel does
not establish published artifact identity.

These updated examples require clean-environment execution evidence under
#154; this guide is a candidate until that evidence is recorded.
