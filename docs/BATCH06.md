# Batch 06 — secure multi-client operation

**Research and documentation deliverable: how several MCP clients share one FL Studio instance safely.** Every claim below is grounded in the implementation (file references given); live multi-client and HTTP qualification evidence from 2026-12-19/20 is cited from private evidence by relative path. The Batch 06 invariant suite (`tests/test_batch06_invariants.py`) is written alongside this document; its run results are recorded at Batch 06 qualification. This page is a design record, not a supported-release claim.

## Isolation model

- **stdio** — each client launches its own server process (`python -m fl_studio_mcp serve`). Every process builds its own `BridgeClient` instance (per-process singleton in `bridge_client.py`) with its own in-process locks; separate clients share only the bridge directory. One client cannot see another client's process state.
- **HTTP** — `flmcp serve-http` runs stateless JSON Streamable HTTP (`server.py`: `streamable_http_app(json_response=True, stateless_http=True)`). There are no protocol sessions to hold or resume, no per-client server state, and every request is authenticated on every method and path before routing.

## Shared-bridge serialization

- All transports funnel through the same file-RPC exchange (`bridge_client.py` `_exchange`): one command file (`mcp_command.json`), one response file (`mcp_response.json`), a controller heartbeat (`mcp_heartbeat.json`) and a durable mutation receipt (`mcp_operation.json`).
- A call holds an in-process lock, then a cross-process byte-range lock on the bridge lock file (`msvcrt.locking` on Windows, `fcntl` elsewhere; the lock file is never deleted, so waiters always lock the same file). Exactly one bridge operation is in flight at any time.
- `workflow_scope` (`mcp_workflow.lock`) serializes a whole MCP call, including its read/modify/readback sequence, across all server processes; both the full server (`server.py` `serialize_fl_calls`) and the remote-profile middleware wrap each call in it.
- Every tracked mutation persists its receipt in `mcp_operation.json` durably (fsync) **before** the command is published, so a terminated client cannot leave an untracked mutation in the shared directory.
- A receipt in `pending`, `unknown` or `partial` blocks any further mutation from any client until reconciliation: `_prepare_recovery` neutralizes an abandoned command and marks the receipt unknown; `acknowledge_recovery` records fresh generation-bound native readback or an explicit local operator disposition.
- FL Studio's live native state is the single source of truth. Receipt publication alone is not proof of the intended postcondition; recovery always establishes the actual state by fresh native reads.

## Conflicting mutations across clients

- `transport.status` results carry an opaque `mutation_revision` when a remote policy is active: SHA-256 over `[identity, latest bridge receipt]` (`_mutation_revision` in `bridge_client.py`), computed under the shared command lock. It is a precondition, not an authorization or request identity.
- `remote_set_tempo` (`remote_profile.py`) refuses a stale revision **before any native dispatch**, twice: the tool compares the revision the client copied from `remote_transport_status`, and `_exchange` re-checks it under the cross-process command lock immediately before the command write, closing the read-to-dispatch window.
- Peer reads never invalidate a revision: read operations never touch the receipt, so the revision changes only when a mutation actually lands.
- A refused mutation returns "Mutation revision is stale; do not replay" and is never dispatched or replayed; the client re-reads status and copies the fresh revision.
- Live evidence: three concurrent clients (two local stdio processes and the remote tunnel) coordinated writes and competing tempo transitions on 2026-12-20 — `evidence/batch05/concurrent-three-clients-20261220.jsonl`.

## Per-client capability scoping

- Full local stdio surface: default `FLMCP_TOOLSETS=compact` (14 tools over the then-255-capability catalog at Batch 06; current surface 15 tools / 267 capabilities), opt-in flat toolsets, resources, prompts, journal and session console (`server.py`).
- Restricted remote profiles (`remote_profile.py`): `FLMCP_REMOTE_PROFILE=read` (three read tools) or `=tempo` (adds `remote_set_tempo`). Configuration is captured at startup; static allowlists are enforced at discovery, invocation and native dispatch. No discovery, dynamic toolsets, resources, prompts, raw/batch RPC or recovery tools are reachable remotely, and remote errors omit local diagnostics.
- Exact-args policy: the remote read tools accept zero arguments and `remote_set_tempo` exactly `{bpm, expected_bpm, expected_revision}`; anything else is refused ("Unexpected or missing remote arguments").
- A03 gate (Batch 06 rule; superseded 2026-12-26): a non-loopback HTTP bind with no explicit remote profile refuses the full surface; `FLMCP_REMOTE_PROFILE=full` now serves the authenticated full surface off-loopback, `read`/`tempo` remain restricted (`server.py` `main()`).

## Authorization and staleness

- Operator-mediated binding (API 45 has no reliable native project identity): the launcher verifies the bridge matches the selected generation, then records the project's structural fingerprint (title, channel, pattern and mixer-track counts, PPQ) in `operator-target-binding.json` and vouches for that identity (`--target <identity> --operator-approve-target`; see BATCH03.md). The capture double-reads: the fingerprint is recorded only after an independently verified native read.
- The remote process binds only with the target identity, the recorded fingerprint and the operator-bound flag; the flag alone fails closed (`build_remote_app` in `remote_profile.py`).
- `require_approval_state` re-reads `project.metadata` immediately before the one dispatch and refuses drift ("local re-approval is required"). Tempo, selection and unsaved-state changes do not count as drift.
- `remote_health` reports `operator_bound` and `approval_state_matches`, so a client can see from health alone why reads stay healthy while writes stay gated. On API 45 `project_binding_verified` stays `false` because the native API cannot produce that flag — expected, not a fault.
- Identity drift refuses: a heartbeat identity differing from the pinned target rejects every bound call before dispatch.

## Disconnects and reconnects

- Stateless HTTP makes reconnects trivial: there is no session to rejoin, so a disconnected client issues new requests and each one re-authenticates. Verified live: a fresh session after disconnect passes discovery and calls (`evidence/batch05/http-live-qualification-20261219.json`).
- stdio processes hold no client-visible session state: durable coordination state lives in the shared bridge files, not in server memory. A client that exits mid-mutation leaves only the shared receipt.
- Receipts let any client reconcile what actually happened after an interruption: the next call reads the receipt and blocks mutations, and `acknowledge_recovery` establishes the postcondition by fresh native readback before anything else mutates.

## Verified invariants (Batch 06)

`tests/test_batch06_invariants.py` pins the cross-transport guarantees, all green in the Batch 06 qualification run: tools take no client-supplied identity parameters (identity always comes from the controller heartbeat); client `_meta` cannot widen the tool surface or bypass policy; the exact-args remote policy blocks smuggled fields before any bridge contact; transport-level authentication holds on every method and path including spoofed privilege headers; the full surface refuses lookalike loopback binds; and the served surface is identical across stdio, stateless JSON HTTP and both protocol eras (subscriptions/listen intentionally unserved over HTTP).

## Documented limits

- Two different projects with the same title and identical structural counts are indistinguishable by the fingerprint (API 45 exposes no project identity). The binding is the operator's explicit vouching for a session, not authenticated project identity.
- Concurrent remote tempo changes use stale-refusal semantics, not queuing or merging: after a peer write lands, a client needs a quiet window and must re-read `remote_transport_status` for a fresh `mutation_revision`. Never refresh the revision to retry an uncertain mutation.
- Claude Code support is documented but untested (see COMPATIBILITY.md); deferred until separately qualified.
- Paid-inference client rows (cloud connectors, IDE extensions, gateway servers) are out of scope for this batch: they appear in COMPATIBILITY.md as "Documented but untested" and have no per-client guide here.

References: BATCH03.md (tunnel flow, operator binding, HTTP serve), COMPATIBILITY.md (client classifications), `bridge_client.py`, `remote_profile.py`, `server.py`, `http_auth.py`.
