# Phase 4 — Forge Adapters + OAuth (`forge/`) → Rust

**Status:** not started. **Gated on:** Phase 3 (Core) passing.

**Scope (verified against live repo, 2026-12-30):** `src/wrench/forge/`, 4,685 lines across 13 files:

| File | Lines | Role |
|---|---:|---|
| `__init__.py` | 1 | |
| `oauth/__init__.py` | 1 | |
| `adapters/__init__.py` | 1 | |
| `exceptions.py` | 46 | |
| `models.py` | 84 | **contains `CIStatus` — the exact dataclass consumed by `CIIconWidget`, Phase 0's POC widget. Keep this cross-reference in mind: Phase 0 only mirrors its shape in Rust manually, it does not actually port this file — so when this phase ports `models.py` for real, reconcile its shape against whatever Phase 0's spike assumed.** |
| `oauth/github_device_flow.py` | 213 | contains the hardcoded `GITHUB_CLIENT_ID` — this is a real, registered GitHub OAuth App; port the literal value unchanged, do not regenerate or request a new one |
| `registry.py` | 382 | the entry-point-based adapter registry (§1.3) |
| `adapters/bitbucket.py` | 460 | |
| `adapters/forgejo.py` | 463 | |
| `adapters/gitlab.py` | 623 | |
| `capability.py` | 742 | `ForgeAdapter` — the common adapter interface all four implement |
| `adapters/github.py` | 812 | |
| `setup_assistant.py` | 857 | **this is VP-8 Step 3 — confirmed fully implemented in this verification pass (see `00-overview-and-verification.md`), not open backlog. Port as existing, working functionality.** |
| **Total** | **4,685 / 13 files** | matches §1.1/§10.1 exactly |

## Rust design (from §1.3 and §3)

- `ForgeAdapter` (today: `capability.py`'s interface, implemented by four adapters registered via `setuptools` entry points in `pyproject.toml`'s `[project.entry-points."wrench.forge_adapters"]` — confirmed unchanged: `github`, `gitlab`, `forgejo`, `bitbucket`) → a Rust `trait ForgeAdapter` + an explicit registry, mirroring the existing plugin pattern rather than flattening it into one monolith (§1.3's explicit guidance).
- `httpx` (forge API calls) → `reqwest` + `tokio`.
- OAuth device flow (`github_device_flow.py`) → the `oauth2` crate (device-flow + authorization-code flow support exists; same client-ID-based model — the existing `GITHUB_CLIENT_ID` carries over unchanged).

## Backlog items relevant to this phase (verified still open, 2026-12-30)

- **`VP-9`** — custom forge domain registration UI + a SourceForge adapter (`src/wrench/forge/adapters/sourceforge.py` confirmed still missing).
- **`VP-26`** — extended multi-forge suite: Codeberg, Azure Repos, Radicle, Gerrit, SourceHut, Tangled adapters (all confirmed still missing, along with `ui/dialogs/forge_review_push_dialog.py`).
- Separately (not a numbered `VP-*` item, but flagged directly in §4's own text): **GitLab/Codeberg/Bitbucket currently only pre-fill a manual personal-access-token page — they don't have real registered OAuth apps the way GitHub does.** §4 calls this out as "a natural point to also start the additional per-forge OAuth apps already flagged as a real gap in `TODO.md`... if that work is happening anyway, doing it once in the new Rust forge layer avoids doing it twice."

None of these are required to complete this phase — they're optional scope-expansion opportunities, analogous to Phase 2 folding in `VP-15`. Decide explicitly whether to take them on here or leave them for a future pass; don't let them silently expand the phase's scope by default.

## Step-by-step

### 1. Read and map before porting
1.1. Read `capability.py` (742 lines) in full first — this is the interface every adapter implements; get the trait design right before porting any individual adapter.
1.2. Read `registry.py` (382 lines) to understand exactly how entry-point discovery currently works, so the Rust registry replicates the same registration semantics (not necessarily the same mechanism — Rust has no direct `setuptools` entry-point equivalent, so decide the Rust-native registration pattern now, e.g. a static registry built at compile time vs. runtime plugin loading).
1.3. Confirm `models.py`'s `CIStatus` shape against whatever Phase 0's spike assumed for its mirrored Rust property (see note in the table above).

### 2. Port the trait and registry
2.1. Port `ForgeAdapter` to `trait ForgeAdapter`.
2.2. Port `registry.py`'s registration/discovery logic to the Rust-native pattern decided in step 1.2.
2.3. Port `exceptions.py` (46 lines) and `models.py` (84 lines) — small, foundational, port early.

### 3. Port adapters, in order of current size/complexity
3.1. `adapters/bitbucket.py` (460) — smallest of the four, port first to validate the trait design against a real implementation.
3.2. `adapters/forgejo.py` (463).
3.3. `adapters/gitlab.py` (623).
3.4. `adapters/github.py` (812) — largest and almost certainly the most exercised adapter (GitHub is the one with a real registered OAuth app); port last among the four so the trait design is already proven by the other three.

### 4. Port OAuth
4.1. Port `oauth/github_device_flow.py` (213) to the `oauth2` crate, carrying the literal `GITHUB_CLIENT_ID` value unchanged.
4.2. If taking on the GitLab/Codeberg/Bitbucket real-OAuth-app gap (see "Backlog items" above) during this phase, design it as an extension of this same OAuth module, not a separate one-off.

### 5. Port the setup assistant (as existing, working functionality)
5.1. Port `setup_assistant.py` (857 lines) — confirmed implemented and wired in (VP-8 Step 3), not a backlog item to design from scratch. Read it in full to understand the current assisted-multi-forge-setup flow before porting.
5.2. Confirm its UI counterpart `ui/dialogs/assisted_forge_setup_dialog.py` (Phase 6 scope) is noted as a cross-phase dependency — the backend here and the dialog there need to stay in sync when both are eventually ported.

### 6. Decide on backlog expansion
6.1. Explicitly decide, before finishing this phase, whether `VP-9` (SourceForge) and/or `VP-26` (Codeberg/Azure Repos/Radicle/Gerrit/SourceHut/Tangled) are in scope for this pass or deferred — don't let the answer default silently either way.

### 7. Interim exposure and parity testing
7.1. Expose via PyO3, same pattern as prior phases.
7.2. Test matrix: at minimum, exercise every adapter's core operations (list repos/PRs/issues, as applicable) and the full GitHub OAuth device-flow end-to-end against a real GitHub app registration — this is the one credential-adjacent flow in this phase that can't be faked with a mock alone for a true parity check.

## Exit criteria
- [ ] All four adapters (GitHub, GitLab, Forgejo, Bitbucket) pass parity testing against their current Python behavior.
- [ ] OAuth device flow works end-to-end with the unchanged `GITHUB_CLIENT_ID`.
- [ ] `setup_assistant.py`'s current behavior is preserved exactly (ported as shipped functionality).
- [ ] A deliberate decision is recorded on whether `VP-9`/`VP-26` were folded in or deferred.

---
Previous: `phase-3-core-git-engine.md` · Next: `phase-5-filesystem-watcher.md`
