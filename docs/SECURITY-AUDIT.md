# Source privacy and tooling audit — 2026-10-25

Scope: the connected private GitHub repository, its two existing commits, tracked
source and documentation, build/test scripts, input readers and the added setup
tool. The remote main head matched the initial local head. The repository is
private and has no Actions workflows. Third-party emulator/toolchain executables
and every external dependency have not been exhaustively audited.

## Results and changes

| Finding | Result / remediation |
|---|---|
| Credentials in existing history | Gitleaks 8.30.1 scanned both commits; no findings |
| Personal names, home-directory paths and personal email addresses in tracked content | No matches in the initial tracked tree/history audit |
| Local instructions and session notes | The audit checks that instruction files, session notes and handoffs stay out of version control. |
| Commit identity | GitHub handle and GitHub noreply address, not a personal mailbox; existing history retained |
| Executable cached data | Replaced pickle deserialization with JSON plus explicitly typed numeric arrays; legacy pickle files are ignored |
| Stale cached data | Source SHA-256 replaces size/mtime-only invalidation |
| Executable constant parsing | Replaced `eval` with integer/name/add/subtract AST parsing |
| Future accidental additions | Expanded ignores for agent notes, media images, caches and credentials; added a path/content history audit |
| Untrusted setup inputs | Bounded ISO/XISO readers; cache versions/identities/resource bounds checked; file hashes recorded; no supplied executable runs |
| Installer cabinet extraction | Not included in the NES setup path; cabinet-based PC discs require selecting an installed maps folder |
| Receipts | Logical source identities and hashes; no source home paths, license keys, account IDs or drive serials |
| Release creation | Fails closed while complete media-to-asset regeneration is missing; no old generated assets passed off as a fresh conversion |

Run `python -I tools/repo_audit.py --history` and Gitleaks before pushing. Audit
output names the affected source path and finding category, never credential
values. The existing pre-push guard remains active. Local generated assets,
ROMs, reports, screenshots, game files and local toolchains remain excluded.

Tests cover expression execution rejection, ignored hostile pickle caches,
JSON round trips, same-size/mtime source changes, ownership-attestation gating,
wrong/truncated cache formats, image extent bounds, source/output overlap and
changed-source staging failures. This is a bounded audit, not a claim that all
code or dependencies are vulnerability-free.

## October 28 setup checkpoint

The source-only setup now supports separate main/terrain products, fresh asset
generation and a blue shared interface with empty developer-path fields. A
source-only package includes the pinned terrain variant, relative file hashes
and notices; modified included source is rejected before generation. Standard
PC ISO cabinet decoding uses the Windows system Cabinet API, bounded input
volumes, allocation/output limits and fixed cache filenames. Disc programs and
executable members are never run or exported. Unsupported cabinet variants
require an installed game folder.

Assembler executables and the required long-branch macro are hash-pinned in
isolated workspaces; ambient compiler include/library paths are overridden.
Displayed errors redact absolute paths; raw generation logs remain local.
The setup tests cover real plain/MSZIP decoding, complete synthetic disc
staging, malformed/unsafe archive rejection, source protection and cancellation.

Build release qualification remains incomplete: fresh navigation fails the
retained route gate. This source/security checkpoint does not assert that the
two-ROM installer has passed complete runtime qualification or hardware tests.
