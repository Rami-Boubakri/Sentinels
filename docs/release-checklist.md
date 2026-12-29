# Sentinels v1.0.0 — Release Checklist

Follow these steps once you have finished testing `release/v1.0.0` locally and are ready to publish **Sentinels v1.0.0** on GitHub.

## 1. Open and Merge the Release Pull Request
1. Open the compare view: https://github.com/Rami-Boubakri/Sentinels/compare/main...release/v1.0.0
2. Create a Pull Request titled `release: prepare Sentinels v1.0.0`.
3. Wait for all required checks to pass:
   - **CI** (`backend`, `frontend`, `e2e`, `docker`, and `ci-ok`)
   - **Security** (`bandit`, `pip-audit`, `npm-audit`, `codeql`, `trivy`)
4. Merge the PR into `main` (merge commit or squash merge) and delete the `release/v1.0.0` branch.

## 2. Tag and Push `v1.0.0`
In PowerShell from your local repository:

```powershell
cd C:\Users\rami0\Desktop\Sentinels
git checkout main
git pull origin main
git tag -a v1.0.0 -m "Sentinels v1.0.0"
git push origin v1.0.0
```

## 3. Watch the Release Workflow
1. Open **Actions → Release** (`https://github.com/Rami-Boubakri/Sentinels/actions/workflows/release.yml`).
2. Confirm all three stages succeed:
   - **Quality gate** (backend ruff/mypy/pytest/red-team + frontend lint/tsc/build)
   - **Build & publish GHCR images** (`ghcr.io/rami-boubakri/sentinels-backend:1.0.0`, `ghcr.io/rami-boubakri/sentinels-frontend:1.0.0`, plus `:latest`, build provenance attestation, and SPDX JSON SBOMs)
   - **Create GitHub Release** (creates **Sentinels v1.0.0** with the `1.0.0` section of `CHANGELOG.md` and attaches both `.spdx.json` SBOM files)

## 4. Post-Release Verification
1. Visit https://github.com/Rami-Boubakri/Sentinels/releases/tag/v1.0.0:
   - Release notes render cleanly.
   - `sentinels-backend-v1.0.0.spdx.json` and `sentinels-frontend-v1.0.0.spdx.json` are attached.
2. Check GitHub Packages (GHCR) visibility:
   - If you want public pulls without authentication, open each package (`sentinels-backend`, `sentinels-frontend`) → **Package settings** → **Change visibility → Public**.
3. *(Optional)* If you prefer editing the release body manually in the GitHub UI, copy the curated summary from `docs/release-notes-v1.0.0.md`.
