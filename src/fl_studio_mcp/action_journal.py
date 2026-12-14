"""In-session write journal and rollback planning for MCP tool calls.

Records mutating tool calls executed by an MCPServer instance without issuing
extra bridge reads during normal calls. Supports rollback via:
  1. ``checkpoint`` — restores an automatic mix checkpoint created by the tool.
  2. ``inverse`` — executes an exact deterministic inverse tool/bridge action
     when the call outcome carried sufficient before-state.
  3. ``fl_undo`` — steps FL Studio's native undo stack (`project.undo`). FL's undo
     is global and unscoped: it also reverts manual edits the user made in FL after
     the journaled call, so rollback only fires it with ``allow_global_undo=True``.
  4. ``manual`` — marks non-reversible actions (saves, renders, file exports).

The journal lives in memory unless a ``persist_path`` is given or
``FLMCP_JOURNAL_PATH`` is set; then it is reloaded on start and saved atomically
after every change, so it survives server restarts.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from . import mix_session
from .bridge_client import _process_lock, _tempo_milli, current_workflow_identity, get_client, native_batch_status
from .protocol import BATCH_ITEM_OUTCOMES, MAX_BATCH_ACTIONS, RPCError, batch_item_outcome, valid_identity

log = logging.getLogger(__name__)

DEFAULT_MAX_ENTRIES = 200
JOURNAL_PATH_ENV = "FLMCP_JOURNAL_PATH"
JOURNAL_FILE_VERSION = 1
_STRATEGIES = frozenset({"checkpoint", "inverse", "fl_undo", "manual", "noop"})
GLOBAL_UNDO_REASON = "global_undo_requires_opt_in"
GLOBAL_UNDO_HINT = (
    "Pass allow_global_undo=True to invoke FL Studio's global Undo "
    "(warning: may undo manual edits made in FL after this call)."
)
PRIOR_SESSION_REASON = "prior_session_requires_opt_in"
PRIOR_SESSION_HINT = (
    "Entry was loaded from a prior server session and may target a different FL project; "
    "verify the same project is open and pass allow_prior_session=True to roll it back."
)

# Tools that mutate external files, connection handles, or undo/journal state itself.
_NON_JOURNALED_TOOLS = frozenset({
    "fl_history",
    "fl_rollback",
    "fl_reconnect",
    "fl_enable_toolsets",
    "mix_checkpoint_save",
    "mix_checkpoint_delete",
    "mix_checkpoint_restore",
    "project_undo",
    "project_redo",
    "project_save_undo",
})

_MANUAL_TOOLS = frozenset({
    "project_save",
    "project_save_as",
    "project_render",
    "project_flp_arrange",
    "project_flp_build",
    "project_flp_add_automation",
    "project_tx_begin",
    "project_tx_queue",
    "project_tx_abort",
    "project_tx_commit",
    "project_version_rollback",
    "project_memory_update",
    "piano_roll_export_midi",
    "piano_roll_export_fsc",
    "piano_roll_import_fsc",
    "piano_roll_set_timeline_selection",
    "audio_slice",
    "audio_capture_live",
    "audio_index_samples",
    "audio_separate_stems",
    "audio_remix_to_flp",
    "audio_synthesize_oneshot",
    "plugin_patch_mine_index",
    "voice_record_and_transcribe",
    "voice_open_gui",
    "transport_play",
    "transport_stop",
    "transport_record",
    "transport_tap_tempo",
    "transport_jog",
    "transport_set_position",
    "transport_set_loop_mode",
    "transport_set_playback_speed",
    "transport_toggle_metronome",
    "transport_toggle_countdown_before_recording",
    "transport_set_recording_options",
    "transport_step_edit",
    "ui_show_window",
    "ui_hide_window",
    "ui_scroll_to_channel",
    "ui_open_piano_roll_for_channel",
    "ui_show_picker",
    "ui_hint",
    "ui_browser_navigate",
    "ui_browser_select",
    "ui_snap_mode",
    "plugin_show_editor",
    "channel_trigger_note",
    "playlist_select_tool",
    "playlist_refresh",
    "arrangement_jump_marker",
    "arrangement_set_selection",
    "arrangement_clear_selection",
    "mixer_select",
    "channel_select",
    "pattern_select",
    "pattern_jump_to_next",
    "pattern_jump_to_previous",
    "mixer_listen",
    "mixer_compare_masking",
    "mixer_peak_watch",
    "mixer_analyze_sections",
    "fl_call_raw",
    "fl_batch",
})


@dataclass
class JournalEntry:
    id: int
    timestamp: str
    tool: str
    args: dict[str, Any]
    ok: bool
    strategy: str  # "checkpoint" | "inverse" | "fl_undo" | "manual" | "noop"
    checkpoint: str | None = None
    inverse: tuple[str, dict[str, Any]] | None = None
    error: str | None = None
    rolled_back: bool = False
    note: str | None = None
    from_prior_session: bool = False
    status: str = "completed"
    identity: dict[str, Any] | None = None
    batch_outcomes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "timestamp": self.timestamp,
            "tool": self.tool,
            "args": self.args,
            "ok": self.ok,
            "status": self.status,
            "strategy": self.strategy,
            "rolled_back": self.rolled_back,
        }
        if self.checkpoint:
            out["checkpoint"] = self.checkpoint
        if self.inverse:
            out["inverse"] = {"action": self.inverse[0], "params": self.inverse[1]}
        if self.error:
            out["error"] = self.error
        if self.note:
            out["note"] = self.note
        if self.identity is not None:
            out["identity"] = dict(self.identity)
        if self.batch_outcomes:
            out["batch_outcomes"] = list(self.batch_outcomes)
        if self.from_prior_session:
            out["from_prior_session"] = True
        return out

    def to_json(self) -> dict[str, Any]:
        out = self.as_dict()
        out["checkpoint"] = self.checkpoint
        out["error"] = self.error
        out["note"] = self.note
        out["inverse"] = [self.inverse[0], self.inverse[1]] if self.inverse else None
        return out

    @classmethod
    def from_json(cls, data: Any) -> JournalEntry | None:
        """Rebuild an entry from `to_json` output, or None when it isn't valid."""
        if not isinstance(data, dict):
            return None
        entry_id, tool, strategy = data.get("id"), data.get("tool"), data.get("strategy")
        if isinstance(entry_id, bool) or not isinstance(entry_id, int) or entry_id < 1:
            return None
        if not isinstance(tool, str) or not tool or not isinstance(strategy, str) or strategy not in _STRATEGIES:
            return None
        args = data.get("args")
        inverse = data.get("inverse")
        parsed_inverse: tuple[str, dict[str, Any]] | None = None
        if inverse is not None:
            if isinstance(inverse, dict):
                inverse = [inverse.get("action"), inverse.get("params")]
            if (not isinstance(inverse, (list, tuple)) or len(inverse) != 2
                    or not isinstance(inverse[0], str) or not isinstance(inverse[1], dict)):
                return None
            parsed_inverse = (inverse[0], dict(inverse[1]))
        if strategy == "inverse" and parsed_inverse is None:
            return None

        def _opt_str(key: str) -> str | None:
            value = data.get(key)
            return value if isinstance(value, str) and value else None

        checkpoint = _opt_str("checkpoint")
        if strategy == "checkpoint" and checkpoint is None:
            return None
        if type(data.get("ok")) is not bool:
            return None
        status = data.get("status", "completed" if data["ok"] else "failed")
        if status not in ("completed", "failed", "pending", "partial", "unknown"):
            return None
        if data["ok"] != (status == "completed"):
            return None
        identity = data.get("identity")
        if identity is not None and not valid_identity(identity):
            return None
        outcomes = data.get("batch_outcomes", [])
        if (not isinstance(outcomes, list) or len(outcomes) > MAX_BATCH_ACTIONS
                or any(outcome not in BATCH_ITEM_OUTCOMES for outcome in outcomes)):
            return None
        return cls(
            id=entry_id,
            timestamp=str(data.get("timestamp") or ""),
            tool=tool,
            args=args if isinstance(args, dict) else {},
            ok=data["ok"],
            status=status,
            identity=identity,
            batch_outcomes=tuple(outcomes),
            strategy=strategy,
            checkpoint=checkpoint,
            inverse=parsed_inverse,
            error=_opt_str("error"),
            rolled_back=bool(data.get("rolled_back", False)),
            note=_opt_str("note"),
        )


_CREDENTIAL_FIELDS = frozenset({
    "apikey", "authorization", "accesstoken", "refreshtoken", "token",
    "password", "passwd", "clientsecret", "secret", "privatekey", "credential", "credentials",
})


def _summarize_args(args: dict[str, Any], secrets: set[str] | None = None) -> dict[str, Any]:
    """Bound nested journal data and omit explicitly named credential fields."""
    secrets = secrets if secrets is not None else set()

    def collect(value, depth=0):
        if depth >= 32:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = "".join(ch for ch in str(key).casefold() if ch.isalnum())
                if normalized in _CREDENTIAL_FIELDS and isinstance(item, str) and item:
                    secrets.add(item)
                else:
                    collect(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                collect(item, depth + 1)

    def summarize(value, depth=0):
        if depth >= 16:
            return {"_summary": "nested data"}
        if isinstance(value, dict):
            compact = {}
            for key, item in value.items():
                normalized = "".join(ch for ch in str(key).casefold() if ch.isalnum())
                compact[key] = "[redacted]" if normalized in _CREDENTIAL_FIELDS else summarize(item, depth + 1)
            return compact
        if isinstance(value, list):
            if len(value) > 20:
                return {"_summary": f"list({len(value)} items)"}
            return [summarize(item, depth + 1) for item in value]
        if isinstance(value, str):
            value = _redact_text(value, secrets)
            if len(value) > 500:
                return value[:500] + f"...({len(value)} chars)"
        return value

    collect(args)
    return summarize(args)


def _redact_text(value: str | None, secrets: set[str]) -> str | None:
    if value is not None:
        for secret in sorted(secrets, key=len, reverse=True):
            value = value.replace(secret, "[redacted]")
    return value


def _extract_strategy(
    tool: str,
    args: dict[str, Any],
    result: Any,
    ok: bool,
) -> tuple[str, str | None, tuple[str, dict[str, Any]] | None, str | None]:
    checkpoint = result.get("checkpoint") if isinstance(result, dict) else None
    has_checkpoint = isinstance(checkpoint, str) and bool(checkpoint)
    if not ok:
        if has_checkpoint:
            return (
                "checkpoint",
                checkpoint,
                None,
                "Call failed after saving a checkpoint; rollback restores the pre-call state.",
            )
        return "noop", None, None, "Call failed; nothing to roll back."
    if tool == "plugin_patch_morph" and isinstance(args, dict):
        pm_action = str(args.get("action") or "").strip().lower()
        if pm_action == "list":
            return "noop", None, None, "Listing saved patch snapshots made no edits."
        if pm_action == "snapshot":
            return "manual", None, None, "Saved a local patch snapshot file; FL Studio state was not modified."
    if isinstance(args, dict) and args.get("dry_run") is True:
        return "noop", None, None, "Dry-run preview made no edits."
    if tool == "mixer_fit_eq2_master" and not has_checkpoint and (
        not (isinstance(args, dict) and args.get("apply") is True)
        or (isinstance(result, dict) and not result.get("applied"))
    ):
        return "noop", None, None, "Plan-only EQ2/Limiter fit made no edits."
    if isinstance(result, dict):
        if result.get("dry_run") is True:
            return "noop", None, None, "Dry-run preview made no edits."
        if tool == "mixer_auto_match_reference" and (
            not result.get("iterations")
            or (result.get("rolled_back") and result.get("best_checkpoint") == checkpoint)
        ):
            return "noop", None, None, "No net master mix changes were retained."
        if has_checkpoint:
            return "checkpoint", checkpoint, None, None
        if tool in {"mixer_auto_fix", "mixer_gain_stage", "mixer_organize"} and not (
            result.get("applied") or result.get("plan") or result.get("planned")
        ):
            return "noop", None, None, "No changes were required."
        if tool == "mixer_auto_unmask" and not (result.get("applied_eq_cuts") or result.get("sidechain")):
            return "noop", None, None, "No masking adjustments were required."
        if tool == "mixer_bulk" and not result.get("results"):
            return "noop", None, None, "No matching mixer tracks were modified."
        if tool in {"plugin_shape_sound", "plugin_patch_morph"} and not (
            result.get("applied") or result.get("applied_count")
        ):
            return "noop", None, None, "No plugin parameters were modified."
        # Exact paired preset navigation inverses.
        if tool == "plugin_next_preset":
            return "inverse", None, ("plugins.prevPreset", _plugin_loc(args)), None
        if tool == "plugin_prev_preset":
            return "inverse", None, ("plugins.nextPreset", _plugin_loc(args)), None
        # When a tool explicitly reports its prior value, capture an exact inverse.
        if tool == "transport_set_tempo":
            before = _tempo_milli(result.get("previous_bpm"))
            after = _tempo_milli(result.get("bpm"))
            if before is not None and after is not None:
                if before == after:
                    return "noop", None, None, "Tempo stayed at the same value."
                return "inverse", None, ("transport.setTempo", {
                    "bpm": before / 1000.0, "expected_tempo_milli": after,
                }), None
        if (
            tool == "mixer_set_volume_db"
            and isinstance(result.get("previous_db"), (int, float))
            and isinstance(args.get("track"), int)
        ):
            return "inverse", None, ("mixer.setVolumeDb", {"track": args["track"], "db": result["previous_db"]}), None
        if tool == "pattern_move" and isinstance(args.get("direction"), int) and args["direction"] in (-1, 1):
            return "inverse", None, ("patterns.move", {"direction": -args["direction"]}), None
    if tool in _MANUAL_TOOLS:
        return "manual", None, None, "Navigation, playback, or file output requires manual handling."
    if tool == "mixer_load_effect":
        slot = _first_loaded_slot(result)
        track = args.get("track") if isinstance(args, dict) else None
        if slot is not None and isinstance(track, int):
            return (
                "inverse",
                None,
                ("mixer.setSlot", {"track": track, "slot": slot, "enabled": False}),
                "FL's API cannot unload plugins; rollback bypasses the added slot.",
            )
    return "fl_undo", None, None, "Reverts via FL Studio's native undo stack (`project.undo`)."


def _plugin_loc(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": args.get("index", 0),
        "slot": args.get("slot", -1),
        "location": args.get("location", "channel"),
    }


def _guarded_tempo_inverse(entry: JournalEntry) -> bool:
    if entry.strategy != "inverse" or entry.identity is None or entry.inverse is None:
        return False
    action, params = entry.inverse
    expected = params.get("expected_tempo_milli")
    return (action == "transport.setTempo" and set(params) == {"bpm", "expected_tempo_milli"}
            and type(expected) is int and 10000 <= expected <= 522000
            and _tempo_milli(params["bpm"]) is not None)


def _first_loaded_slot(result: Any) -> int | None:
    if not isinstance(result, dict):
        return None
    loaded = result.get("loaded")
    if isinstance(loaded, list) and len(loaded) == 1 and isinstance(loaded[0], dict):
        slot = loaded[0].get("slot")
        if isinstance(slot, int):
            return slot
    return None


def default_journal_path() -> Path:
    """Where the MCP server keeps its persistent journal: `<bridge dir>/action_journal.json`."""
    from .paths import bridge_dir

    return bridge_dir() / "action_journal.json"


def _resolve_persist_path(persist_path: str | Path | None) -> Path | None:
    if persist_path is not None and str(persist_path).strip():
        return Path(persist_path).expanduser()
    env = os.environ.get(JOURNAL_PATH_ENV, "").strip()
    if env:
        return Path(os.path.expandvars(env)).expanduser()
    return None


def _quarantine(path: Path, reason: str) -> Path | None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = path.with_name(f"{path.name}.corrupt-{stamp}")
    try:
        os.replace(path, target)
    except OSError as exc:
        log.warning("Action journal %s is unreadable (%s) and could not be moved aside: %s", path, reason, exc)
        return None
    log.warning("Action journal %s is unreadable (%s); moved it to %s", path, reason, target)
    return target


class ActionJournal:
    """Thread-safe bounded log of mutating tool calls, optionally persisted to disk.

    `persist_path` (or the `FLMCP_JOURNAL_PATH` environment variable) turns on
    persistence; without either the journal stays in memory. The server passes
    `default_journal_path()`.
    """

    def __init__(
        self,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        *,
        persist_path: str | Path | None = None,
        persist: bool = True,
    ) -> None:
        self._lock = Lock()
        self._entries: deque[JournalEntry] = deque(maxlen=max(1, max_entries))
        self._next_id = 1
        self._pending: deque[JournalEntry] = deque(maxlen=self._entries.maxlen)
        self._read_only_tools: set[str] = set()
        self._persist_path = _resolve_persist_path(persist_path) if persist else None
        self.quarantined_path: Path | None = None
        # Set when the persisted file exists but couldn't be read (AV scan, sharing lock):
        # saving would replace the earlier sessions' history, so saves wait for a re-read.
        self._load_failed = False
        self._load_error: str | None = None
        if self._persist_path is not None:
            with self._store():
                pass

    @property
    def persist_path(self) -> Path | None:
        return self._persist_path

    # -- persistence -------------------------------------------------------

    def _read_persisted(self) -> tuple[list[JournalEntry], int] | None:
        """Entries and next id from the persisted file; None when absent or quarantined.

        Raises `OSError` when the file exists but can't be read right now.
        """
        path = self._persist_path
        if path is None:
            return None
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except UnicodeDecodeError:
            self.quarantined_path = _quarantine(path, "not UTF-8")
            if self.quarantined_path is None:
                raise OSError("Corrupt journal could not be preserved")
            return None
        try:
            data = json.loads(raw)
        except ValueError as exc:
            self.quarantined_path = _quarantine(path, f"invalid JSON: {exc}")
            if self.quarantined_path is None:
                raise OSError("Corrupt journal could not be preserved") from exc
            return None
        rows = data.get("entries") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            self.quarantined_path = _quarantine(path, "no entries list")
            if self.quarantined_path is None:
                raise OSError("Corrupt journal could not be preserved")
            return None
        entries = [e for e in (JournalEntry.from_json(row) for row in rows) if e is not None]
        for entry in entries:
            entry.from_prior_session = True
        if len(entries) != len(rows):
            log.warning("Skipped %d invalid entries in action journal %s", len(rows) - len(entries), path)
        entries.sort(key=lambda e: e.id)
        stored_next = data.get("next_id") if isinstance(data, dict) else None
        next_id = max((e.id for e in entries), default=0) + 1
        if isinstance(stored_next, int) and not isinstance(stored_next, bool) and stored_next > next_id:
            next_id = stored_next
        return entries, next_id

    @contextmanager
    def _store(self):
        """Serialize refresh and write across independent journal instances."""
        with self._lock:
            path = self._persist_path
            if path is None:
                yield True
                return
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                lock = _process_lock(path.with_name(path.name + ".lock"), time.monotonic() + 5)
                lock.__enter__()
            except (OSError, TimeoutError) as exc:
                self._load_failed = True
                self._load_error = str(exc)
                yield False
                return
            try:
                yield self._refresh_locked()
            finally:
                lock.__exit__(None, None, None)

    def _refresh_locked(self) -> bool:
        try:
            loaded = self._read_persisted()
        except OSError as exc:
            self._load_failed = True
            self._load_error = str(exc) or type(exc).__name__
            log.warning("Journal refresh failed; existing history left untouched: %s", exc)
            return False
        self._load_failed = False
        self._load_error = None
        prior, next_id = loaded or ([], 1)
        # Keep local session ownership only for the exact persisted row. Other
        # clients' edits or a replacement row cannot acquire local rollback authority.
        local = {e.id: e for e in self._entries if not e.from_prior_session}
        for i, entry in enumerate(prior):
            previous = local.get(entry.id)
            if previous is not None:
                left, right = previous.to_json(), entry.to_json()
                left.pop("from_prior_session", None)
                right.pop("from_prior_session", None)
                if left == right:
                    prior[i] = previous
        self._entries.clear()
        self._entries.extend(prior)
        for entry in self._pending:
            entry.id = next_id
            next_id += 1
            self._entries.append(entry)
        self._next_id = next_id
        return True

    def _save_locked(self) -> bool:
        """Publish a fresh snapshot while both locks are held."""
        path = self._persist_path
        if path is None:
            return True
        if self._load_failed:
            return False
        payload = {
            "version": JOURNAL_FILE_VERSION,
            "next_id": self._next_id,
            "entries": [e.to_json() for e in self._entries],
        }
        tmp_name: str | None = None
        try:
            body = json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":"))
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
            tmp_name = None
            self._pending.clear()
            return True
        except (OSError, TypeError, ValueError) as exc:
            log.warning("Could not save action journal to %s: %s", path, exc)
            return False
        finally:
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    def mark_read_only(self, tool_name: str) -> None:
        with self._lock:
            self._read_only_tools.add(tool_name)

    def should_record(self, tool_name: str) -> bool:
        if tool_name in _NON_JOURNALED_TOOLS:
            return False
        with self._lock:
            return tool_name not in self._read_only_tools

    def record(
        self,
        tool: str,
        args: dict[str, Any] | None,
        *,
        result: Any = None,
        ok: bool = True,
        error: str | None = None,
    ) -> JournalEntry | None:
        if not self.should_record(tool):
            return None
        safe_args = dict(args) if isinstance(args, dict) else {}
        from .protocol import batch_error, incomplete_status

        effective_ok = ok is True
        effective_err = error
        batch_outcomes = ()
        if isinstance(result, dict) and "ok" in result and result["ok"] is not True:
            effective_ok = False
            effective_err = effective_err or str(result.get("error") or "Tool status is false or malformed")
        if tool == "fl_batch":
            records = result.get("results") if isinstance(result, dict) else None
            detail = batch_error(records)
            if isinstance(records, list):
                batch_outcomes = tuple(batch_item_outcome(row) for row in records[:MAX_BATCH_ACTIONS])
            if detail:
                effective_ok = False
                effective_err = effective_err or detail
        status = incomplete_status(result, batch=tool == "fl_batch")
        if tool == "fl_batch" and isinstance(result, dict):
            requested = safe_args.get("actions")
            if isinstance(requested, list):
                names = [item["action"] if isinstance(item, dict) and isinstance(item.get("action"), str)
                         else None for item in requested]
                status = native_batch_status(names, records) or status
            elif detail and status is None:
                status = "unknown"
        if status is None and isinstance(error, str) and "execution status unknown" in error.lower():
            status = "unknown"
        if status is not None:
            effective_ok = False
            strategy, checkpoint, inverse, note = (
                "manual", None, None, "Operation has not established completed execution; reconcile before rollback.")
        else:
            status = "completed" if effective_ok else "failed"
            strategy, checkpoint, inverse, note = _extract_strategy(tool, safe_args, result, effective_ok)
        secrets: set[str] = set()
        summarized_args = _summarize_args(safe_args, secrets)
        with self._store() as ready:
            entry = JournalEntry(
                id=self._next_id,
                timestamp=datetime.now(timezone.utc).isoformat(),
                tool=tool,
                args=summarized_args,
                ok=effective_ok,
                status=status,
                identity=current_workflow_identity(),
                batch_outcomes=batch_outcomes,
                strategy=strategy,
                checkpoint=checkpoint,
                inverse=inverse,
                error=_redact_text(effective_err, secrets),
                note=note,
            )
            self._next_id += 1
            self._entries.append(entry)
            if self._persist_path is not None:
                self._pending.append(entry)
            if ready:
                self._save_locked()
            return entry

    def history(
        self,
        *,
        limit: int = 25,
        include_failed: bool = True,
        include_rolled_back: bool = True,
        tool_prefix: str | None = None,
    ) -> dict[str, Any]:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        prefix = (tool_prefix or "").strip().lower()
        with self._store() as ready:
            rows = list(reversed(self._entries))
            total = len(self._entries)
        filtered = []
        for entry in rows:
            if not include_failed and not entry.ok:
                continue
            if not include_rolled_back and entry.rolled_back:
                continue
            if prefix and not entry.tool.lower().startswith(prefix):
                continue
            filtered.append(entry.as_dict())
            if len(filtered) >= limit:
                break
        rollbackable = sum(
            1 for entry in rows
            if not entry.rolled_back and (
                (entry.ok and entry.strategy in {"checkpoint", "inverse", "fl_undo"})
                or (not entry.ok and entry.strategy == "checkpoint")
            )
        )
        return {
            "total_recorded": total,
            "rollbackable_count": rollbackable,
            "returned": len(filtered),
            "entries": filtered,
            "persistence_current": ready and not self._pending,
        }

    def clear(self) -> int:
        """Drop journal history only after a successful fresh read."""
        with self._store() as ready:
            if not ready:
                raise OSError("Cannot clear an unreadable journal")
            count = len(self._entries)
            old_entries, old_pending = list(self._entries), list(self._pending)
            self._entries.clear()
            self._pending.clear()
            if not self._save_locked():
                self._entries.extend(old_entries)
                self._pending.extend(old_pending)
                raise OSError("Journal clear could not be persisted")
            return count

    def mark_rolled_back(self, entry_id: int) -> bool:
        """Flag one entry as rolled back (persisted). False when the id isn't journaled."""
        with self._store() as ready:
            if not ready:
                return False
            for entry in self._entries:
                if entry.id == entry_id:
                    previous = entry.rolled_back
                    entry.rolled_back = True
                    if self._save_locked():
                        return True
                    entry.rolled_back = previous
                    return False
        return False

    def rollback(
        self,
        *,
        steps: int | None = None,
        entry_id: int | None = None,
        dry_run: bool = True,
        allow_fl_undo: bool = True,
        allow_global_undo: bool = False,
        allow_prior_session: bool = False,
        skip_blocked: bool = False,
    ) -> dict[str, Any]:
        """Plan or execute a rollback of the newest active entries.

        Executing stops at the first entry it can't revert (an `fl_undo` entry
        without the global-undo opt-in, a prior-session entry without
        `allow_prior_session`, a `manual` entry): reverting older entries
        underneath a newer edit that stays in place can leave the project in a
        state that never existed. `skip_blocked=True` skips such entries and
        keeps going instead.

        `fl_undo` entries step FL's global undo stack, which also reverts manual
        edits made in FL since the call. They only run when both `allow_fl_undo`
        and `allow_global_undo` are True; otherwise they are skipped with
        `reason="global_undo_requires_opt_in"` and a hint. Entries loaded from a
        prior server session (persisted journal) also require `allow_prior_session=True`
        so restarting the server and opening a different FL project cannot silently
        apply track-indexed inverses or checkpoints to the wrong project.
        """
        with self._store() as ready:
            if not ready or self._pending:
                return {"ok": False, "error": "Journal persistence is uncertain; reconcile before rollback"}
            return self._rollback_locked(
                steps=steps, entry_id=entry_id, dry_run=dry_run,
                allow_fl_undo=allow_fl_undo, allow_global_undo=allow_global_undo,
                allow_prior_session=allow_prior_session, skip_blocked=skip_blocked,
            )

    def _rollback_locked(self, *, steps, entry_id, dry_run, allow_fl_undo,
                         allow_global_undo, allow_prior_session, skip_blocked):
        if steps is not None and entry_id is not None:
            raise ValueError("Specify either steps or entry_id, not both")
        if entry_id is None:
            steps = 1 if steps is None else steps
            if steps < 1:
                raise ValueError("steps must be at least 1")
        candidates = [
            e for e in reversed(self._entries)
            if not e.rolled_back and e.strategy != "noop" and (
                e.ok or e.strategy == "checkpoint" or e.status in ("pending", "partial", "unknown"))
        ]
        if entry_id is not None:
            targets: list[JournalEntry] = []
            found = False
            for entry in candidates:
                targets.append(entry)
                if entry.id == entry_id:
                    found = True
                    break
            if not found:
                raise ValueError(f"Active journal entry {entry_id} not found")
        else:
            targets = candidates[:steps]

        global_undo_ok = allow_fl_undo and allow_global_undo
        plan = []
        needs_opt_in = False
        needs_prior_opt_in = False
        for entry in targets:
            strategy_ok = entry.strategy in {"checkpoint", "inverse"} or (
                entry.strategy == "fl_undo" and global_undo_ok
            )
            unbound_tempo = entry.tool == "transport_set_tempo" and not _guarded_tempo_inverse(entry)
            prior_blocked = bool(entry.from_prior_session) and not allow_prior_session and entry.strategy != "manual"
            actionable = strategy_ok and not prior_blocked and not unbound_tempo
            step_info: dict[str, Any] = {
                "id": entry.id,
                "tool": entry.tool,
                "strategy": entry.strategy,
                "actionable": actionable,
            }
            if entry.from_prior_session:
                step_info["from_prior_session"] = True
            if entry.checkpoint:
                step_info["checkpoint"] = entry.checkpoint
            if entry.inverse:
                step_info["inverse"] = {"action": entry.inverse[0], "params": entry.inverse[1]}
            if entry.note:
                step_info["note"] = entry.note
            if unbound_tempo:
                step_info["reason"] = "Tempo rollback requires the original generation and both observed values."
            elif prior_blocked:
                step_info["requires_opt_in"] = True
                step_info["reason"] = PRIOR_SESSION_REASON
                needs_prior_opt_in = True
            elif entry.strategy == "fl_undo" and allow_fl_undo and not allow_global_undo:
                step_info["requires_opt_in"] = True
                step_info["reason"] = GLOBAL_UNDO_REASON
                needs_opt_in = True
            plan.append(step_info)

        hints = [h for flag, h in ((needs_prior_opt_in, PRIOR_SESSION_HINT), (needs_opt_in, GLOBAL_UNDO_HINT)) if flag]
        combined_hint = " ".join(hints) if hints else None

        if dry_run or not targets:
            preview: dict[str, Any] = {
                "ok": True,
                "dry_run": dry_run,
                "count": len(plan),
                "plan": plan,
            }
            if combined_hint:
                preview["hint"] = combined_hint
            return preview

        client = None
        results: list[dict[str, Any]] = []
        skipped_ids: list[int] = []
        all_ok = True
        stopped_at: int | None = None
        for entry, step_info in zip(targets, plan):
            if not step_info["actionable"]:
                skipped = {**step_info, "ok": False, "skipped": True}
                if step_info.get("reason") == PRIOR_SESSION_REASON:
                    skipped["hint"] = PRIOR_SESSION_HINT
                elif step_info.get("reason") == GLOBAL_UNDO_REASON:
                    skipped["hint"] = GLOBAL_UNDO_HINT
                else:
                    skipped.setdefault("reason", "Requires manual revert or allow_fl_undo=True.")
                results.append(skipped)
                skipped_ids.append(entry.id)
                all_ok = False
                if not skip_blocked or entry.status in ("unknown", "partial", "pending"):
                    stopped_at = entry.id
                    break
                continue
            try:
                if entry.identity is not None:
                    client = client or get_client()
                    current = client.call("meta.ping")
                    if (not isinstance(current, dict) or current.get("identity") != entry.identity
                            or current.get("project_state") != "ready"):
                        raise RuntimeError("Journal entry belongs to a different controller/project generation")
                # Persist an unknown outcome before invoking a potentially
                # non-idempotent inverse. A crash cannot make it retryable.
                previous = (entry.ok, entry.status, entry.strategy, entry.note)
                strategy = entry.strategy
                entry.ok, entry.status, entry.strategy = False, "unknown", "manual"
                entry.note = "Rollback dispatched or interrupted; verify the native state before further undo."
                if not self._save_locked():
                    entry.ok, entry.status, entry.strategy, entry.note = previous
                    raise OSError("Could not persist rollback intent; no undo dispatched")
                if strategy == "checkpoint" and entry.checkpoint:
                    outcome = mix_session.restore(entry.checkpoint, dry_run=False)
                    step_ok = isinstance(outcome, dict) and outcome.get("ok") is True
                elif strategy == "inverse" and entry.inverse:
                    client = client or get_client()
                    act, params = entry.inverse
                    try:
                        outcome = client.call(act, **params)
                    except RPCError as error:
                        if entry.tool == "transport_set_tempo" and error.status == "rejected":
                            uncertain = (entry.ok, entry.status, entry.strategy, entry.note)
                            entry.ok, entry.status, entry.strategy, entry.note = previous
                            if not self._save_locked():
                                entry.ok, entry.status, entry.strategy, entry.note = uncertain
                        raise
                    step_ok = isinstance(outcome, dict) and outcome.get("ok", True) is True
                    if step_ok and entry.tool == "transport_set_tempo":
                        step_ok = (_tempo_milli(outcome.get("previous_bpm")) == params["expected_tempo_milli"]
                                   and _tempo_milli(outcome.get("bpm")) == _tempo_milli(params["bpm"]))
                elif strategy == "fl_undo" and global_undo_ok:
                    client = client or get_client()
                    outcome = client.call("project.undo")
                    step_ok = isinstance(outcome, dict) and outcome.get("ok", True) is True
                else:
                    raise RuntimeError(f"Entry {entry.id} has no usable {entry.strategy} data")
                from .protocol import incomplete_status
                step_ok = step_ok and incomplete_status(outcome) is None
                if step_ok:
                    uncertain = (entry.ok, entry.status, entry.strategy, entry.note)
                    entry.ok, entry.status, entry.strategy, entry.note = previous
                    entry.rolled_back = True
                    if not self._save_locked():
                        entry.rolled_back = False
                        entry.ok, entry.status, entry.strategy, entry.note = uncertain
                        raise RuntimeError("Undo dispatched but journal persistence could not be verified")
                else:
                    all_ok = False
                results.append({**step_info, "ok": step_ok, "result": outcome})
                if not step_ok:
                    break
            except Exception as exc:
                all_ok = False
                results.append({**step_info, "ok": False, "error": str(exc)})
                break
        out: dict[str, Any] = {
            "ok": all_ok,
            "dry_run": False,
            "count": len(results),
            "results": results,
            "skipped": skipped_ids,
        }
        remaining = [e.id for e in targets[len(results):]] if stopped_at is not None else []
        if remaining:  # stopped early: older entries were left alone
            out["stopped_at"] = stopped_at
            out["not_attempted"] = remaining
            stop_hint = (
                f"Rollback stopped at entry {stopped_at}, which can't be reverted with these options, so older "
                "entries were left alone rather than reverted underneath it. Revert it by hand, pass the opt-in "
                "it needs, or pass skip_blocked=True to skip blocked entries and keep going."
            )
            combined_hint = f"{combined_hint} {stop_hint}" if combined_hint else stop_hint
        if combined_hint:
            out["hint"] = combined_hint
        return out


_DEFAULT_JOURNAL: ActionJournal | None = None
_DEFAULT_LOCK = Lock()


def get_journal() -> ActionJournal:
    """The process-wide fallback journal (created on first use)."""
    global _DEFAULT_JOURNAL
    with _DEFAULT_LOCK:
        if _DEFAULT_JOURNAL is None:
            _DEFAULT_JOURNAL = ActionJournal()
        return _DEFAULT_JOURNAL
