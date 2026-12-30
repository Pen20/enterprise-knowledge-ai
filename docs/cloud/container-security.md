# Cloud Container Security Assessment

Assessment date: 2026-12-30

## Container hardening

Both cloud containers were migrated to digest-pinned
Docker Hardened Images using Python 3.14 and Debian 13.

Runtime identity: UID 65532, GID 65532.

Published commit: 2ffcf82945e0770220c14b616f8cfa69ae63ae56

## Validation results

- Python regression tests: 413 passed.
- Container integration: passed.
- Corpus integrity: passed.
- Frontend corpus isolation: passed.
- GitHub Actions publication: passed.

## ECR basic scanning

| Severity | Original image | Hardened image |
|---|---:|---:|
| Critical | 2 | 0 |
| High | 5 | 0 |
| Medium | 8 | 0 |

Results apply independently to the API and frontend images.

## Python dependency audit

Tool: pip-audit 2.10.1.

90 dependencies audited per image.

One distinct moderate-severity vulnerability was identified:

- Package: Pillow 13.0.0
- CVE: CVE-2026-137940
- Advisory: GHSA-rr9w-vmjp-9cg9
- Fixed release: not available at assessment time.

Pillow is required by Streamlit.

Static inspection found no direct application usage of ImageMath
or image-upload functionality matching the inspected patterns.

This preliminary exposure assessment does not establish
non-exploitability.

## Release decision

- ECR security gate: PASSED.
- Python security gate: REVIEW REQUIRED.
- Production authorization: PENDING.

Monitor the upstream Pillow advisory and repeat the dependency
audit upon availability of a corrected release.

No vulnerability suppression has been applied.
