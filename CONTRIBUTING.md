# Contributing

This early-stage MIT-licensed project welcomes real, reproducible issues and improvements. It uses synthetic examples and was developed with AI assistance; maintainer review remains important.

## How to suggest an improvement

- Open an issue describing an actual use case, expected behaviour and a minimal synthetic example. Please do not include confidential datasets, personal data or production credentials.
- Before a pull request, run `python -m unittest discover -s tests -v` and include relevant tests for fixes and changes.
- Keep error reports free of input values; explain any changes to the report contract. New checks should be documented and configuration should fail closed on invalid contracts. For changes to snapshots, test both successful verification and corrupted or incomplete bundles.
- If code or documentation was AI-assisted, disclose that in the pull request and verify its behaviour yourself.

## Maintenance practice

A maintainer should reproduce issues, triage real bug/feature requests, review proposed patches, maintain compatibility with the JSON report schema and publish release notes only for actual changes. Do not create fictitious users, issues, stars, commits, reviews, downloads or adoption statistics. Meaningful adoption takes time.
