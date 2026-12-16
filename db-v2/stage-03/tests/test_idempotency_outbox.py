# -*- coding: utf-8 -*-
"""Idempotency atomic local model, long operation state machine and outbox coupling (11 scenarios)."""
from __future__ import annotations

import threading
import time

import pytest
import logical_guards as G


def test_i01_local_command_new_then_replay_same_result():
    store = {}
    effects = []

    def effect():
        effects.append(1)
        return {"effect": "created", "id": "E1"}

    assert G.execute_local_idempotent(store, "scope", "k1", "digest-A", effect) == ("new", {"effect": "created", "id": "E1"})
    assert G.execute_local_idempotent(store, "scope", "k1", "digest-A", effect) == ("replay", {"effect": "created", "id": "E1"})
    assert effects == [1]
    assert len(store) == 1 and store[("scope", "k1")]["status"] == "completed"


def test_i02_same_key_different_digest_conflict_preserves_first_result():
    store = {}
    G.execute_local_idempotent(store, "scope", "k1", "digest-A", lambda: {"v": 1})
    with pytest.raises(G.GuardError) as e:
        G.execute_local_idempotent(store, "scope", "k1", "digest-B", lambda: {"v": 2})
    assert e.value.code == "idempotency_conflict"
    assert store[("scope", "k1")]["result"] == {"v": 1}
    assert store[("scope", "k1")]["payload_digest"] == "digest-A"
    assert G.execute_local_idempotent(store, "scope", "k1", "digest-A", lambda: {"v": 3}) == ("replay", {"v": 1})


def test_i03_effect_failure_rolls_back_reservation_and_retry_runs():
    store = {}

    def boom():
        raise RuntimeError("effect failed")

    with pytest.raises(RuntimeError):
        G.execute_local_idempotent(store, "scope", "k1", "digest-A", boom)
    assert store == {}
    assert G.execute_local_idempotent(store, "scope", "k1", "digest-A", lambda: "ok") == ("new", "ok")


def test_i04_concurrent_same_key_one_effect_one_new_others_replay():
    store = {}
    lock = threading.Lock()
    effects = []

    def effect():
        effects.append(threading.get_ident())
        time.sleep(0.05)
        return {"effect": 1}

    results = []
    errors = []

    def worker():
        try:
            results.append(G.execute_local_idempotent(store, "scope", "k1", "digest-A", effect, lock=lock))
        except Exception as ex:
            errors.append(ex)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(effects) == 1
    outcomes = [r[0] for r in results]
    assert outcomes.count("new") == 1 and outcomes.count("replay") == 4
    assert all(r[1] == {"effect": 1} for r in results)


def test_i05_uncommitted_record_is_not_replayed():
    store = {}
    assert G.idempotency_decide(store, "scope", "k1", "d") == ("new", None)
    with pytest.raises(G.GuardError) as e:
        G.idempotency_decide(store, "scope", "k1", "d")
    assert e.value.code == "idempotency_in_progress"
    G.idempotency_complete(store, "scope", "k1", {"r": 1})
    assert G.idempotency_decide(store, "scope", "k1", "d") == ("replay", {"r": 1})
    with pytest.raises(G.GuardError) as e2:
        G.idempotency_decide(store, "scope", "k1", "other")
    assert e2.value.code == "idempotency_conflict"


def test_i06_long_operation_happy_path_and_forbidden_transitions():
    assert G.long_idempotency_transition("received", "start") == "in_progress"
    assert G.long_idempotency_transition("in_progress", "complete") == "completed"
    for state, event in [("completed", "start"), ("completed", "complete"), ("received", "complete"),
                         ("failed_terminal", "start"), ("conflict", "start"), ("received", "retryable_fail")]:
        with pytest.raises(G.GuardError) as e:
            G.long_idempotency_transition(state, event)
        assert e.value.code == "invalid_idempotency_transition"


def test_i07_long_operation_retryable_retry_and_terminal_conflict():
    s = "received"
    s = G.long_idempotency_transition(s, "start")
    assert s == "in_progress"
    s = G.long_idempotency_transition(s, "retryable_fail")
    assert s == "failed_retryable"
    s = G.long_idempotency_transition(s, "start")
    assert s == "in_progress"
    assert G.long_idempotency_transition(s, "terminal_fail") == "failed_terminal"
    assert G.long_idempotency_transition("received", "conflict") == "conflict"
    assert G.long_idempotency_transition("in_progress", "conflict") == "conflict"


def test_o01_outbox_apply_writes_effect_and_processed_together():
    outbox = {"ev1": {"type": "release_activated", "payload": {"r": 1}}}
    processed, effects = {}, {}
    result = G.apply_outbox_event(outbox, processed, effects, "ev1", lambda ev: {"applied": ev["payload"]})
    assert result == "applied"
    assert effects["ev1"] == {"applied": {"r": 1}}
    assert processed["ev1"]["status"] == "processed"
    assert G.validate_outbox_state(processed, effects) is True


def test_o02_outbox_duplicate_is_idempotent_no_second_effect():
    outbox = {"ev1": {"type": "x", "payload": {}}}
    processed, effects = {}, {}
    calls = []

    def effect(ev):
        calls.append(1)
        return {"n": 1}

    assert G.apply_outbox_event(outbox, processed, effects, "ev1", effect) == "applied"
    assert G.apply_outbox_event(outbox, processed, effects, "ev1", effect) == "duplicate"
    assert calls == [1]
    assert len(effects) == 1 and len(processed) == 1


def test_o03_outbox_effect_failure_leaves_no_processed_marker():
    outbox = {"ev1": {"type": "x", "payload": {}}}
    processed, effects = {}, {}

    def failing(ev):
        raise RuntimeError("effect failed")

    with pytest.raises(RuntimeError):
        G.apply_outbox_event(outbox, processed, effects, "ev1", failing)
    assert processed == {} and effects == {}
    # retry can apply once after failure
    assert G.apply_outbox_event(outbox, processed, effects, "ev1", lambda ev: {"ok": True}) == "applied"
    assert "ev1" in processed and "ev1" in effects


def test_o04_processed_without_effect_is_rejected_and_missing_event_rejected():
    with pytest.raises(G.GuardError) as e:
        G.validate_outbox_state({"ev1": {"status": "processed"}}, {})
    assert e.value.code == "outbox_effect_missing"
    with pytest.raises(G.GuardError) as e2:
        G.apply_outbox_event({}, {}, {}, "missing", lambda ev: {"ok": 1})
    assert e2.value.code == "outbox_event_missing"
    # effect handler returning nothing is rejected without marking processed
    outbox = {"ev1": {"type": "x", "payload": {}}}
    processed, effects = {}, {}
    with pytest.raises(G.GuardError) as e3:
        G.apply_outbox_event(outbox, processed, effects, "ev1", lambda ev: None)
    assert e3.value.code == "outbox_effect_missing"
    assert processed == {} and effects == {}
    # corrupt processed dict with missing effect detected on replay too
    processed["ev1"] = {"status": "processed"}
    with pytest.raises(G.GuardError) as e4:
        G.apply_outbox_event({"ev1": {"type": "x"}}, processed, {}, "ev1", lambda ev: {"ok": 1})
    assert e4.value.code == "outbox_effect_missing"
