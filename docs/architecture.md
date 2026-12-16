<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Architecture and Ownership Boundary

## Purpose

This repository owns the vehicle-computer side of the KUKSA vehicle-data
boundary. It publishes a stable contract to independently deployable Aos
services and contains platform components that follow an OEM-controlled
platform/FOTA qualification lifecycle.

```text
DEVELOPMENT HOST                       AOS VEHICLE COMPUTER

CARLA -> VISS 3.1 -> CARLA provider -> KUKSA Databroker -> Aos service
                     [this repository]  [platform]         [separate repository]
```

The CARLA VISS-to-KUKSA provider is a development-only simulation adapter. A
production vehicle replaces it with one or more platform providers backed by
CAN, SOME/IP, DDS, or OEM-specific interfaces. Both kinds of provider publish
the same versioned KUKSA/VSS contract.

The telemetry service is not part of this repository. It may use only the
published contract and KUKSA API; it must not import the provider, connect to
CARLA/VISS, or depend on VM launcher and provisioning code.

For the accepted demo architecture, Brake Health and Tire Health are
QM-domain maintenance/inspection applications. Aos IAM/KUKSA permissions and
the outbound VDP allowlist provide least privilege and defense in depth; they
do not allocate a safety goal or vehicle-motion authority. The external
Vehicle Gateway remains the final authoritative boundary for the QM-origin
channel and independently denies arbitrary VSS, motion and safety-critical
operations.

## Interface compatibility

### Vision-only Camera Access

The [Camera store](../contracts/camera-access/store.v1.json) has an independent
512-MiB ext4 backing file, per-Unit UUID, fixed Camera SELinux context and native
bootstrap dependency chain. It does not relabel shared workdirs or reuse VDP
storage. Refuse a nonempty unmounted target or contradictory identity instead
of silently hiding/migrating data. Source only verifies this owner after boot.

The Vision branch adds [independent Camera Access](../camera-access/README.md)
with a bounded core and a separate native IPC/OEM profile. Vision has its own VM
and OEM camera package; it does not install VDP/Brake/Tire or adopt their slot.
Gateway capture, Camera Access admission and Perception inference have separate
ownership. The existing native OEM lifecycle is reused only after a distinct
Camera Access target is qualified. Source-only tests grant no native resource,
credential, deployment or motion authority. See its
[fixed frame profile](../contracts/camera-access/profile.json) and
[native activation boundary](../camera-access/native-activation.md). The explicit
`aos-image-vision` specialist target supplies its own bootstrap/resource rather
than changing Main's `aos-image-vm`. Source, targeted compile and live native
acceptance are separate gates; no installed Vision acceptance is implied.

The implemented data boundary uses these versioned interfaces. The selected
integration manifest owns the exact image and source identity:

| Input | Interface value |
| --- | --- |
| AosVM Databroker VSS tree | VSS 5.0 |
| CARLA-side VISS projection | VSS 6.0-compatible standard paths |
| KUKSA Databroker | 0.5.0 |
| KUKSA API | `kuksa.val.v1` |
| Service CPU architecture | `arm64` |

Base telemetry uses standard paths common to VSS 5.0 and VSS 6.0.
The VDP V3 profile additionally exposes the eight accepted CARLA
wheel-slip overlay signals for this demo; it does not expose hidden wear/friction
truth. See [contract compatibility](contract-compatibility.md).

## Runtime and Storage Boundary

The provider is an independently signed platform component managed by the Aos
Service Manager `systemd-slot-component` runtime. The rootfs owns the runtime,
systemd profile, fixed `aos-vdp` identity, health checks, KUKSA integration,
SELinux policy, and persistent-store mount. The provider component owns only
its immutable executable payload and runtime libraries.

The demonstration AosVM uses a fully allocated 512 MiB ext4 image inside the
existing encrypted workdirs volume and mounts it at the stable component root
with `vehicle_data_provider_store_t`. This preserves the required isolation
without relabelling AosCore workdirs. It is a demo backend, not the selected
production vehicle storage architecture.

## Authorization Boundary

The target architecture minimizes changes to upstream Eclipse KUKSA Databroker.
Current integration retains the explicit scope-path and source-timestamp
[compatibility patches](contract-compatibility.md#kuksa-authorization-compatibility-seam);
it must not be described as byte-for-byte unmodified upstream.
The separately packaged removable current-release KUKSA Authorization
Compatibility helper belongs to the Factory/System layer under
`authorization/aos-kuksa-compat/`; it is outside the Vehicle Data Platform
FOTA payload. The current branch implements it as a separately removable
source/Yocto package containing one unprivileged Service helper, one short
root-owned verifier-preparation executable and one separately confined,
networkless Provider-credential one-shot. Provider issuance is not reachable
through the Service socket/API. A second Factory-integration package owns only
the dedicated token initializer, volatile cleanup and finite systemd drop-ins.
The selected Factory image includes these packages. Exact image provenance and
scoped native permission, boot, externalOFF and serial-update results are in
the [current baseline](https://github.com/alexmaninblack/aosedge-sdv-demo/blob/main/docs/qualification/current-baseline.md).
The complete negative and qualification matrix remains separate.

A SOTA service declares its requested KUKSA paths and modes in Aos metadata.
Service Manager registers them and injects a per-instance `AOS_SECRET`. The
helper calls Aos IAM `GetPermissions` for the fixed `kuksa` resource on every
issue/renewal and maps only the currently registered exact paths and supported
modes into a short-lived, path-scoped JWT. IAM `r` maps to KUKSA `read`; IAM
`rw` maps to KUKSA `actuate`; IAM `w`, unknown modes, wildcards, malformed
paths, partial trimming, `provide` and `create` reject the complete issuance.
The helper stores neither Service identity nor a duplicate permission/policy
database. KUKSA trusts only the prepared per-Unit public verifier.

The Provider is separate trusted OEM Platform integration with fixed
`aos-vdp` identity. It receives no authority from the Service helper. A fixed
seven-day, exact-path RS256 JWT is prepared from the same per-Unit PKCS#11 trust
root by the separate one-shot process and is consumed only through systemd
credentials. Its persistent source is isolated in the root-owned mode-`0700`
`/var/lib/aos-kuksa-provider` state directory, outside the VDP component store;
VDP receives only systemd's private credential snapshot. An hourly systemd
job renews an authentic token in its last 24 hours and refreshes only the
active VDP service if its credential snapshot differs. There is no renewal
daemon or exact in-session revocation claim; expiry is enforced at the next
KUKSA authentication/reconnect.

VDP v1-v3 capability profiles are immutable build selections. The normal Demo
Control preparation uses the current common runtime with one selected profile;
V1/V2 do not activate typed advisory even when common code is present. Historical
profile-only source prebuilds are not the current product preparation path.
The outbound v3 implementation accepts only the two contract-owned service,
path and canonical schema combinations, while the Gateway remains the final
application authority. No VDP application store, log database, tenant quota or
runtime authorization service is introduced.

Existing manually issued, path-scoped tokens remain temporary qualification
fixtures only. The target broker signing key is established per Unit and
protected through the Aos IAM/certificate-module and PKCS#11 integration.
Token issuance, signing material, `AOS_SECRET`, and private keys must never be
committed, baked into a Factory Image, or placed in payloads, command lines, or
logs.

OEM approval remains a lifecycle decision outside this repository. Before the
final explicit OEM authorization, the release workflow presents the exact
artifact and metadata digests, requested permissions, target, validation
evidence and owning-team acceptance. Passing tests never auto-approve, and
AosCloud remains the authoritative lifecycle record.

## Current Status

The integration [current baseline](https://github.com/alexmaninblack/aosedge-sdv-demo/blob/main/docs/qualification/current-baseline.md)
selects the controller image and exact release evidence. Native IAM permissions,
KAC, per-Unit trust, selected-peer mTLS, common-runtime VDP FOTA and typed V3
advisory are implemented. IAM's
`enablePermissionsHandler: true` is Factory configuration, independent of
provisioning.

The [implementation matrix](https://github.com/alexmaninblack/aosedge-sdv-demo/blob/main/docs/architecture/current-implementation.md)
maps component requirements to current owners and evidence. The recorded M1
runtime passed serial platform/service updates, ignition and offline profiles;
those passes do not establish model calibration, every security negative,
host sleep/wake, general-public distribution or a stock-upstream AosCore build.
