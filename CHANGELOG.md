# Changelog

## 0.2.0

- Add optional `snapshot` command, which validates a private copy and publishes a new bundle only when checks pass.
- Add `verify` command, which checks byte lengths and SHA-256 digests then revalidates the bundled CSV against its bundled contract.
- Preserve the original validation CLI and version 1 JSON report format.
- Expand automated testing to cover mutated snapshots, incomplete manifests, failed validation, path collisions, and bundle CLI behaviour.
- Add a Mermaid architecture diagram and document the Power BI snapshot integration, privacy considerations, and manifest limitations.
- Correct initial release documentation and package licence metadata to reflect the MIT licence.

## 0.1.0

- Initial dependency-free CSV validator with strict JSON schema configuration, typed and composite-key checks, bounded value-free diagnostic reports and explicit exit codes.
- Synthetic order dataset, SQLite reference-integrity gate, and reporting view demonstration.
- Power Query and DAX source examples, documentation, tests, and CI configuration.

This changelog describes source-code versions. Public releases and external contributions are claimed only when independently verified.
