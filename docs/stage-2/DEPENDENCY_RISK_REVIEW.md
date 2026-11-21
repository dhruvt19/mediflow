# Stage 2 residual dependency review

**Engineering-only decision recorded.** Actual owner response: “Approve engineering testing only.” The exact 370 entries are bound by the approval digest through 22 December 2026. Production, clinical use and internet-exposed deployment remain unapproved.

The proposed acceptance is limited to local synthetic development and provider-free CI through 22 December 2026. It does not approve internet-exposed application deployment or use of real patient data/provider credentials. Every exact advisory is listed in DEPENDENCY_RISK_ACCEPTANCE.json with its package/version/severity/fix state, owner and reassessment trigger.

## Current scanned artifacts

- **backend: 316 package/advisory instances**, 124 distinct advisories; severities {'LOW': 103, 'HIGH': 107, 'MEDIUM': 99, 'UNKNOWN': 7}; advertised fixes 3. Image `sha256:2f40dcec2c4d8283db5bbc47c536d931368c38b2369bd4cade587fd4bdd38950`. Scan `trivy-backend-patched.json` at 2026-11-22T02:20:06.261145+05:30.
- **frontend: 54 package/advisory instances**, 33 distinct advisories; severities {'MEDIUM': 33, 'LOW': 17, 'UNKNOWN': 3, 'HIGH': 1}; advertised fixes 0. Image `sha256:7ac42f6b2f5798eb92c6ea1437a3407cad6520673a85ecf2778ebf93a1303efa`. Scan `trivy-frontend-current.json` at 2026-11-22T02:18:17.3100032+05:30.

## Remediation before this decision

Frontend application lockfile remediation removed seven moderate findings; its clean npm audit is zero. Host/project dnspython was patched to 2.9.2. Runtime packaging tools were upgraded and obsolete base pip metadata removed. The frontend now uses the same pinned Node binary in a minimal nonroot Debian 13 runtime; the earlier critical zlib finding and global npm tooling findings are absent from its current actual-image scan. The new libc update was installed in the backend and copied as a checksum-verified real Debian package into the frontend, with matching package records. No SBOM or vulnerability record was deleted to reduce counts.

## What remains uncertain

Vendor-unfixed OS findings remain real unresolved scanner findings, including any high-severity entries above. Reachability is not proven absent. Three backend setuptools findings originate in pip's embedded build-component inventory, whereas runtime setuptools is 84.2.1; this distinction is preserved and is not a clean-scan claim. The complete JSON ledger, scan hashes and image IDs make the proposed scope reviewable.

## Enforcement

Without an actual owner response the security gate fails. Engineering acceptance expires on the proposed date and cannot authorize production. A new advisory, new fix, changed severity or installed version fails exact matching. Changed exposure requires re-review. Production scope remains unapproved even if engineering testing is accepted. All severities remain visible.
