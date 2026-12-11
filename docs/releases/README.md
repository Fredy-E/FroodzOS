# FroodzOS release identity and qualification

**Latest alpha: `v0.3.0-alpha.1`, FroodzOS 0.3 Hellcat — ARM64 Alpha, for the Lenovo 83N3 and a declared scope only
([release notes](RELEASE-NOTES-0.3.0-alpha.1-hellcat.md), [scope](SUPPORT-MATRIX-0.3.md)).** Before it: `v0.2.0-alpha.2` Chaffee
([release notes](RELEASE-NOTES-0.2.0-alpha.2-chaffee.md), [scope](SUPPORT-MATRIX-0.2.md)), a security update of `v0.2.0-alpha.1`
([release notes](RELEASE-NOTES-0.2.0-alpha.1-chaffee.md)). First alpha: `v0.1.0-alpha.1` Maverick
([release notes](RELEASE-NOTES-0.1.0-alpha.1-maverick.md), [scope](SUPPORT-MATRIX-0.1.md)).

- [Exact owner-selected naming authority](CODENAMES.md): all 25 selected pairings; unchanged original document.
- [Current evidence and blockers](CURRENT.md): observed versus accepted versus open.
- [Promotion and publication policy](POLICY.md): engineering gates, version namespaces and authorization.
- [Recommended milestone scopes](ROADMAP.md): future engineering recommendations, not dates/promises.
- 0.4 Viper drafts: [proposed scope](SUPPORT-MATRIX-0.4.md), [safety contract](SAFETY-0.4.md), [release notes skeleton](RELEASE-NOTES-0.4.0-alpha.1-viper.md). Not accepted, not released.
- 0.5 Raptor drafts: [proposed scope](SUPPORT-MATRIX-0.5.md), [known limitations](KNOWN-LIMITATIONS-0.5.md), [beta criteria](BETA-CRITERIA.md), [release notes skeleton](RELEASE-NOTES-0.5.0-beta.1-raptor.md). Not accepted, nothing built or released.
- [Maverick alpha target](0.1-maverick.md): scope and unmet exit criteria, not shipped release notes.

Machine records are `release/codenames.json`, `release/current.json` and
`release/boards/lenovo-83n3.json`. They describe development and experimental
board status, not approval receipts. Future exact-build records belong in
`release/manifests/`; no fictitious build record is created for this work.

From the project root, `python -B tools/validate_release.py` performs a bounded,
read-only metadata consistency check. It prints `DEVELOPMENT_METADATA_ONLY`
and `qualification: NOT_EVALUATED`; exit0 is **not** package, hardware or release
acceptance. `python -B -m unittest discover -s tests` runs inert regression
checks; for this project, Linux execution is gated to the named CachyOSBuilder
UID/EUID1001 with clean PATH. Windows fixtures use the Hermes scratch directory.
No installer, network, privilege, boot or media operation is performed.

The validator pins the exact original naming-document bytes, compares every
selected mapping/display/slug, refuses duplicate JSON keys and malformed version
literals, and admits only this development-status snapshot. It is not an
independent approval service or hostile-filesystem atomic snapshot. Future
status/promotion changes require evidence and a separately reviewed update; do
not edit a boolean to manufacture approval.

Adopting these records does not relabel the working UKI/SFS/GRUB/persistence
markers, change `/etc/os-release`, create a tag, or publish anything. Component
versions remain independent of the product version.
