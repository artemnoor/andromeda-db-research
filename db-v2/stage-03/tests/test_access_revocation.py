# -*- coding: utf-8 -*-
"""Defects E/F: fail-closed access matrix (14 scenarios), server identity, valid_period, egress emit gate."""
from __future__ import annotations

import threading
import time

import pytest
import logical_guards as G
from stage031_helpers import explicit, identity, make_grant, make_request, scope

NOW = "2026-03-01T00:00:00+00:00"


def test_e01_explicit_scope_active_grant_allowed():
    assert G.access_allowed(make_grant(), make_request(), now=NOW) is True


def test_e02_wrong_organization_denied():
    assert G.access_allowed(make_grant(), make_request(req_scope=scope(org="ORG-B")), now=NOW) is False


def test_e03_wrong_module_denied():
    assert G.access_allowed(make_grant(), make_request(req_scope=scope(module="curriculum")), now=NOW) is False


def test_e04_wrong_object_denied():
    assert G.access_allowed(make_grant(), make_request(req_scope=scope(obj="P2")), now=NOW) is False


def test_e05_wrong_release_denied():
    assert G.access_allowed(make_grant(), make_request(req_scope=scope(release="R2")), now=NOW) is False


def test_e06_wrong_data_status_or_operation_denied():
    assert G.access_allowed(make_grant(), make_request(req_scope=scope(status="draft")), now=NOW) is False
    assert G.access_allowed(make_grant(), make_request(operation="write"), now=NOW) is False
    assert G.access_allowed(make_grant(permission="read"), make_request(operation="export"), now=NOW) is False


def test_e07_revoked_grant_denied():
    assert G.access_allowed(make_grant(status="revoked"), make_request(), now=NOW) is False


def test_e08_expired_grant_denied():
    g = make_grant(valid_from="2025-01-01T00:00:00+00:00", valid_to="2026-02-01T00:00:00+00:00")
    assert G.access_allowed(g, make_request(), now=NOW) is False


def test_e09_future_grant_denied():
    g = make_grant(valid_from="2026-04-01T00:00:00+00:00", valid_to="2026-07-01T00:00:00+00:00")
    assert G.access_allowed(g, make_request(), now=NOW) is False


def test_e10_unknown_missing_period_or_missing_now_denied():
    g = make_grant()
    g.pop("valid_period")
    assert G.access_allowed(g, make_request(), now=NOW) is False
    bad = make_grant(valid_period={"unknown": True})
    assert G.access_allowed(bad, make_request(), now=NOW) is False
    bad2 = make_grant(valid_period={"start": None, "end": "2026-07-01T00:00:00+00:00",
                                    "open_start": False, "open_end": False})
    assert G.access_allowed(bad2, make_request(), now=NOW) is False
    # explicit open start/end is valid
    open_g = make_grant(valid_period={"start": None, "end": None, "open_start": True, "open_end": True})
    assert G.access_allowed(open_g, make_request(), now=NOW) is True
    # no authoritative server time -> fail closed
    req = make_request()
    req.pop("now")
    assert G.access_allowed(g, req) is False


def test_e11_grant_scope_unknown_omitted_or_missing_denied():
    for bad_scope in (
        {"organization": {"kind": "unknown"}, "module": explicit("admission"), "object": explicit("P1"),
         "release": explicit("R1"), "status": explicit("published")},
        {"organization": {"kind": "omitted"}, "module": explicit("admission"), "object": explicit("P1"),
         "release": explicit("R1"), "status": explicit("published")},
        {"organization": explicit("ORG-A"), "module": explicit("admission"), "object": explicit("P1"),
         "release": explicit("R1")},
    ):
        g = make_grant(grant_scope=bad_scope)
        assert G.access_allowed(g, make_request(), now=NOW) is False


def test_e12_request_scope_unknown_omitted_or_missing_denied():
    g = make_grant()
    for dim in G.SCOPE_DIMENSIONS:
        s = scope()
        s[dim] = {"kind": "unknown"}
        assert G.access_allowed(g, make_request(req_scope=s), now=NOW) is False
        s2 = scope()
        s2.pop(dim)
        assert G.access_allowed(g, make_request(req_scope=s2), now=NOW) is False
    s3 = scope()
    s3["organization"] = {"kind": "omitted"}
    assert G.access_allowed(g, make_request(req_scope=s3), now=NOW) is False


def test_e13_explicit_unrestricted_and_not_applicable_semantics():
    unrestricted = {d: {"kind": "unrestricted"} for d in G.SCOPE_DIMENSIONS}
    g_unr = make_grant(grant_scope=unrestricted)
    assert G.access_allowed(g_unr, make_request(), now=NOW) is True
    # omitted/unknown request is NOT matched by unrestricted grant
    s = scope()
    s["module"] = {"kind": "omitted"}
    assert G.access_allowed(g_unr, make_request(req_scope=s), now=NOW) is False
    s2 = scope()
    s2["module"] = {"kind": "unknown"}
    assert G.access_allowed(g_unr, make_request(req_scope=s2), now=NOW) is False
    # not_applicable matches only explicit not_applicable request
    na = {d: {"kind": "not_applicable"} for d in G.SCOPE_DIMENSIONS}
    g_na = make_grant(grant_scope=na)
    assert G.access_allowed(g_na, make_request(req_scope=na), now=NOW) is True
    assert G.access_allowed(g_na, make_request(), now=NOW) is False
    # explicit grant does not satisfy unrestricted request
    s3 = scope()
    s3["module"] = {"kind": "unrestricted"}
    assert G.access_allowed(make_grant(), make_request(req_scope=s3), now=NOW) is False


def test_e14_server_identity_only_and_version_binding():
    g = make_grant()
    assert G.access_allowed(g, make_request(ident=identity(roles=("reader",))), now=NOW) is True
    # missing server identity
    req = make_request()
    req.pop("server_identity")
    assert G.access_allowed(g, req, now=NOW) is False
    # client-claimed identity cannot substitute
    req2 = make_request()
    req2["server_identity"] = {"source": "client", "actor_ref": "actor-1", "roles": ["reader"],
                               "authorization_version": "1"}
    assert G.access_allowed(g, req2, now=NOW) is False
    # role mismatch / actor mismatch / authorization_version mismatch
    assert G.access_allowed(g, make_request(ident=identity(roles=("other",))), now=NOW) is False
    actor_grant = make_grant(role_ref=None, actor_ref="actor-1")
    assert G.access_allowed(actor_grant, make_request(ident=identity()), now=NOW) is True
    assert G.access_allowed(actor_grant, make_request(ident=identity(actor_ref="attacker")), now=NOW) is False
    assert G.access_allowed(g, make_request(ident=identity(authorization_version="2")), now=NOW) is False


def test_f01_filter_visible_rows_fail_closed():
    g = make_grant()
    ident = identity()
    base = {"organization": "ORG-A", "module": "admission", "object": "P1",
            "release": "R1", "status": "published"}
    rows = [
        dict(base, id=1),
        dict(base, id=2, organization="ORG-B"),
        dict(base, id=3, revoked=True),
        dict(base, id=4, status="draft"),
        dict(base, id=5, status=None),
        {k: v for k, v in dict(base, id=6).items() if k != "module"},
    ]
    visible = G.filter_visible_rows(g, rows, now=NOW, identity=ident)
    assert [r["id"] for r in visible] == [1]
    assert G.filter_visible_rows(dict(g, status="revoked"), rows, now=NOW, identity=ident) == []
    assert G.filter_visible_rows(g, rows, now="2027-01-01T00:00:00+00:00", identity=ident) == []
    assert G.filter_visible_rows(g, rows, now=NOW, identity=identity(source="client")) == []


def test_f02_emit_gate_denies_stale_epoch_and_revoked_after_compute_started():
    coord = G.EpochCoordinator(epoch=1)
    grant = make_grant(grant_id="G1")
    request = make_request()
    lease = coord.begin_compute("G1")
    assert coord.emit_gate(lease, dict(grant), request, now=NOW, grant_id="G1") is True
    # revoke commits after compute started -> old lease loses right to emit even
    # if caller still holds a stale repeatable-read copy of active grant
    new_epoch = coord.revoke("G1")
    assert new_epoch == 2
    with pytest.raises(G.GuardError) as e:
        coord.emit_gate(lease, dict(grant), request, now=NOW, grant_id="G1")
    assert e.value.code == "emit_denied_revoked"
    # new compute lease cannot emit with revoked fresh grant
    lease2 = coord.begin_compute("G1")
    with pytest.raises(G.GuardError) as e2:
        coord.emit_gate(lease2, dict(grant, status="revoked"), request, now=NOW, grant_id="G1")
    assert e2.value.code == "emit_denied_revoked"
    # epoch mismatch independent of revoked set/model
    coord2 = G.EpochCoordinator(epoch=5)
    lease_old = coord2.begin_compute("G2")
    coord2.revoke("OTHER")
    with pytest.raises(G.GuardError) as e3:
        coord2.emit_gate(lease_old, dict(grant, id="G2"), request, now=NOW, grant_id="G2")
    assert e3.value.code == "emit_denied_stale_epoch"
    # fresh access failure at gate also denies
    coord3 = G.EpochCoordinator(epoch=1)
    lease3 = coord3.begin_compute("G3")
    with pytest.raises(G.GuardError) as e4:
        coord3.emit_gate(lease3, make_grant(grant_id="G3", status="expired"), request, now=NOW, grant_id="G3")
    assert e4.value.code == "emit_denied_access"


def test_f03_revoke_waits_for_in_flight_emit_and_blocks_new_emits():
    coord = G.EpochCoordinator(epoch=1)
    grant = make_grant(grant_id="G1")
    request = make_request()
    lease = coord.begin_compute("G1")
    events = []

    def emit():
        def do_emit():
            events.append("emit_start")
            time.sleep(0.25)
            events.append("emit_end")
            return "chunk"
        coord.emit_gate(lease, dict(grant), request, now=NOW, grant_id="G1", emit_fn=do_emit)

    emitter = threading.Thread(target=emit)
    emitter.start()
    time.sleep(0.05)
    t0 = time.monotonic()
    coord.revoke("G1")
    revoke_elapsed = time.monotonic() - t0
    events.append("revoked")
    emitter.join(timeout=2)
    assert not emitter.is_alive()
    assert revoke_elapsed >= 0.15, revoke_elapsed
    assert events == ["emit_start", "emit_end", "revoked"]
    # subsequent chunk with same lease denied after revoke
    with pytest.raises(G.GuardError) as e:
        coord.emit_gate(lease, dict(grant), request, now=NOW, grant_id="G1")
    assert e.value.code == "emit_denied_revoked"
    # no new emit can slip in while/after revoke
    lease_new = coord.begin_compute("G1")
    with pytest.raises(G.GuardError) as e2:
        coord.emit_gate(lease_new, dict(grant, status="revoked"), request, now=NOW, grant_id="G1")
    assert e2.value.code == "emit_denied_revoked"
