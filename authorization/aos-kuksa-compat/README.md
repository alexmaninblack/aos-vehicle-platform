<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Current-Release KUKSA Authorization Compatibility Boundary

This directory implements the accepted source boundary for the separately
packaged, removable `aos-kuksa-auth-compat` Factory/System component. Its
Yocto recipe builds the unprivileged helper, the short root-owned protected
verifier-preparation executable, a strictly separate networkless fixed
Provider-credential one-shot and package-owned tests. Package/image and live
qualification remain separate gates.

The helper is outside the Vehicle Data Platform FOTA payload, both functional
SOTA services, upstream Eclipse KUKSA, analytics logic and the subsequent
Service-to-KUKSA data path. It runs as dedicated `aos-kac:aos-kac`, owns one
private Unix socket and obtains current authority only by calling native Aos
IAM `GetPermissions` for the implicit fixed resource `kuksa` on every issue or
renewal.

The shared Factory Image configuration enables `enablePermissionsHandler: true`
independently of provisioning. The unprovisioned image contains only
non-secret package/configuration and signer/verifier-preparation seams. After
provisioning, one Unit-specific protected `kuksa-jwt` key is created; private
bytes never leave PKCS#11, and only the verified public key is reconstructed in
volatile runtime state for KUKSA. The selected image retains the explicit
[compatibility patches](../../docs/contract-compatibility.md#kuksa-authorization-compatibility-seam);
this is not byte-identical upstream KUKSA.

The accepted Service mapping is exact and non-widening:

- IAM `r` becomes KUKSA `read:<exact-path>`;
- IAM `rw` becomes KUKSA `actuate:<exact-path>` because the pinned KUKSA
  actuation scope includes read; and
- IAM `w`, unknown modes, wildcards, malformed paths, partial trimming,
  `provide` and `create` reject the complete issuance.

Issued JWTs use the frozen `RS256` profile, 300-second lifetime, renewal after
180 seconds and bounded recovery before expiry. The Service bootstrap keeps
`AOS_SECRET` out of the analytics process and atomically writes only the
short-lived JWT to its private volatile token location. The helper persists no
Service identity, permission database, JWT or Cloud state and adds no Cloud
dependency to offline-local renewal.

The trusted OEM Provider is a separate Platform integration. It receives no
authority from the Service daemon/API. The package-local Provider one-shot
accepts no caller input and prepares exactly one `aos-vdp` RS256 JWT: array
audience `kuksa.val`, seven-day lifetime and the frozen 27-entry exact-path
scope. A valid existing root-owned mode-`0600` token is reused until its final
24 hours. A missing token or an authentic token inside that renewal window
(including an expired one) is atomically replaced. Invalid existing tokens
are rejected. There is no Provider socket, IAM/Cloud call, renewal daemon,
wildcard, `create` or `actuate` scope.
The source token is root-owned mode `0600` under the root-only
`/var/lib/aos-kuksa-provider` state directory. VDP receives only a private
systemd credential snapshot and has no access to that source directory.
On a provisioned system an hourly, networkless systemd job starts the same
finite signing unit. If an active VDP still holds the previous credential,
the job refreshes only that VDP service and checks its new snapshot. It leaves
an inactive VDP stopped and does not restart the broker.
A finite networkless comparer asks PID 1 to project only the VDP credential
into its private credential directory, then returns equality by exit status.

The source generates only the pinned native IAM v6/common v2 C++ gRPC stubs
at build time. Runtime requests use fixed TLS loopback `127.0.0.1:8090`, Aos
CA trust and expected server name `main`; callers cannot select an endpoint,
resource, subject, claim or signing input. The only local interface is the
mode-`0660` Unix socket owned by `aos-kac:aos-kuksa-clients`.

The signer uses the official OpenSSL PKCS#11 provider and exact private-object
URI without a PIN value. Both executables receive credential ID
`kuksa-jwt-pin` only through systemd `LoadCredential`. The verifier and
Provider processes have separate units and SELinux domains. The verifier
process
performs a protected sign/verify self-test and atomically publishes only the
public PEM under `/run`; no private key, PIN, JWT or persistent helper state is
packaged.
