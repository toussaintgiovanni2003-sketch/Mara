# MaRa transport and field validation plan

Stage 2 provides an offline browser queue and server sync. These phases extend MaRa toward independent peers. Each phase has a testable exit condition. Use fictional reports throughout.

| Phase | Work | Exit condition |
| --- | --- | --- |
| **1. Transport simulator and evidence** | Build a versioned logical envelope, durable peer state and separate device and human receipts. Exercise lost replies, duplicates, expiration and restarts with two local peers. | A report reaches one recipient inbox exactly once. The sender shows only evidence it received. A retry and restart preserve that behavior. |
| **2. Household membership and pairing** | Scope report access to a household, enroll devices, and define receipt issuer authentication, key rotation and lost-device handling. Move richer browser queue state to IndexedDB when required. | Another household cannot read or acknowledge a report. An unverified device cannot impersonate a member. Demonstrate the disconnected revocation limit. |
| **3. Meshtastic bench integration** | Verify compatible hardware and regional settings. Review the Python SDK's GPL-3.0 distribution implications. Prototype USB serial, measure encoded size on pinned firmware and bound retries. Compare MeshCore if needed. | Two independent peers with internet disabled exchange a synthetic check-in and authenticated receipt over radios. Explicit human acknowledgement returns separately. |
| **4. Phones and field tests** | Choose native companion or local gateway after the bench test. Verify two physical phones, onboarding, reconnection and third-node relay behavior. Add a household check-in view that makes evidence visible. | Complete and record the two-phone drill, then repeat with a temporary relay outage. Record delivery rates, confirmation times, duplicates and observed limitations. |
| **5. AI evaluation and incident grouping** | Benchmark the current synthetic Naive Bayes model against a scikit-learn text baseline. Measure abstention and per-class errors. Evaluate time-window and semantic grouping as advisory features. | Publish independent synthetic evaluation results. A human reviewer can confirm or reject suggested groupings. Classification stays outside the delivery path. |

## Run Phase 1

From the repository root with Python dependencies installed:

```sh
python -m mara.transport.simulator
```

The command uses two temporary SQLite databases and an in-process simulator. It prints the sender’s evidence after local save, loss of the recipient’s reply, successful retry, and explicit acknowledgement. No hardware or network is used.

The simulator checks packet identity against a trusted endpoint supplied by the test harness. Cryptographic identity and household authorization belong to Phase 2. The JSON envelope is a logical simulator format. Phase 3 will measure a separate compact wire encoding and add an airtime-aware retry schedule. The prototype can reconstruct a receipt from the committed inbox row after a restart. The simulator exposes candidate receipts for replay until expiry. A real adapter needs a bounded policy for requesting and retrying those receipts.

[Meshtastic routing and documented ACK behavior](https://meshtastic.org/docs/overview/mesh-algo/) · [Meshtastic Python SDK](https://github.com/meshtastic/python) · [MeshCore](https://github.com/meshcore-dev/MeshCore)

## Phase 2 progress

The signed simulator layer pairs devices by manually verified Ed25519 public-key fingerprints and persists its allowlist in SQLite. Each signature binds the serialized packet to the local household ID. The receiving peer rejects packets from unknown or locally revoked keys before applying a report or receipt. Revocation takes effect on each peer that receives the roster change. It cannot erase history from a disconnected device.

This is an authenticated simulator prototype. It does not encrypt payloads, implement browser/API household access, provision production signing keys, or distribute roster changes automatically. The Android standalone practice APK exercises a single phone locally while mobile pairing and radio work continue.

## Phase 3 progress

The directed signed radio frame, optional Python adapter, operator CLI and fake-radio checks are implemented. The [two-radio drill](RADIO_BENCH.md) is the remaining physical acceptance test. The first drill uses zero relay hops, one recipient, and manual retry.
