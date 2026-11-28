<!-- SPDX-FileCopyrightText: 2026 EPAM Systems, Inc. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Camera Access on the retained Jetson Secondary

The Jetson binding reuses `camera-access-v1` and its existing store, native
unit, health adapter, Safe Stop and durable recovery. The reported runtime
type is `jetson-orin-nano-secondary-camera-access`; it is distinct from the
plugin name, native profile name and `camera-access` payload identity.

The current wired Lab host is `192.168.247.1`. The physical binding admits
only `wss://192.168.247.1:6443` with the existing `127.0.0.1` TLS server
identity. It does not accept the VM's `10.0.0.1` address or arbitrary peers.
Existing VM and VDP targets retain their exact original endpoint rules.
This is transport selection, not evidence that a Source is enrolled or a
Gateway is listening. Before deployment the existing Source owner must
restore the same Unit/node binding and project its existing scoped
credentials. No credential, PIN or signed component payload is in the base.

The integration image supplies the runtime and empty store bootstrap.
Camera Access itself is installed through AosEdge, then reported by both the
native runtime and Cloud. Perception/Assessment remain standard crun
services. No standalone Update Manager or whole-OS runtime is added.

## Assessment publication during Perception replacement

Exchange keeps one latest Perception result. A successful `latest` read
also records one reference for the pair it returned, with its original
publication time, exact binding, frame descriptors and producer identity.
When native display is enabled the reference carries only the bounded
display detection projection for those same frames.

An Assessment result can use that reference after a newer result replaces
the latest slot. It must match the original pair and satisfy the original
one-second expiry when Exchange sends it to the Gateway. Re-reading does
not renew the reference. A newer delivery, a stream change, successful
publication for that input, expiry or detach releases it. The IPC schema, latest-only
lookup and the Gateway's replay and frame-matching rules stay the same.

Targeted native tests must cover the physical type/address pair, foreign
address and VDP/store substitution, alongside the unchanged VM tests.
Physical NVMe boot, first retained-node component delivery and Source
reconnect remain separate qualification gates.
