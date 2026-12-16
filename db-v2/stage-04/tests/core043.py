"""Run the expanded typed academic release and independent data-level assertions."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
from threading import Barrier, Event, Thread
from urllib.parse import quote
import time

from integrated042 import (ORG, CHANNEL, STAGE, activate, deploy_runtime, extract, isolated,
                           json, project, put, rejected, Sessions, success)
from academic043 import SOURCE_REVISION, FIXTURE_SOURCE, build, serialize

LEGACY = {"program", "plan", "rule", "pool", "tuition"}
POLICY = "043-core"
PARTNER = "joint-partner"
EXTRACT = "SELECT a041.extract_academic(%s,%s,%s,%s,%s,%s,%s,%s)"


def inputs():
    product = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    assert subprocess.check_output(["git","rev-parse","HEAD"], cwd=product, text=True).strip() == SOURCE_REVISION
    return build(product,Path(os.environ["ANDROMEDA_OFFICIAL_042"]))


def config(admin,slice_):
    names=sorted({kind for kind,_ in slice_.facts} | {"classification"})
    admin.execute("INSERT INTO r041.policy VALUES (%s,%s,%s,%s)",(ORG,CHANNEL,POLICY,names))
    with admin.cursor() as cur:
        cur.executemany("INSERT INTO r041.policy_requirement VALUES (%s,%s,%s,%s,'typed-042',%s)",
            [(ORG,CHANNEL,POLICY,kind,["program"] if kind in {"plan","tuition","rule"} else []) for kind in names])
    admin.execute("SELECT r041.seal_policy(%s,%s,%s)",(ORG,CHANNEL,POLICY))
    admin.execute("INSERT INTO r041.policy_head VALUES (%s,%s,%s)",(ORG,CHANNEL,POLICY))
    admin.commit()


@dataclass
class Published:
    ids: dict
    digests: dict
    components: dict
    manifest: str
    classification_controls: dict


def stage(sessions, records, ids, *, override=None):
    checksums={}
    components={}
    with sessions.connect("reviewer") as reviewer:
        for key in records:
            ver=ids[key]
            record=success(reviewer,"SELECT a041.inspect_typed(%s,%s)",(ORG,ver))[0]
            assert record is not None, key
            checksum=record["digest"]
            success(reviewer,"SELECT a041.review_typed(%s,%s,%s,'verified source and scope')",(ORG,ver,checksum))
            checksums[key]=checksum
    with sessions.connect("editor") as editor:
        for key,item in records.items():
            ver=ids[key]
            if key==next(iter(records)):
                assert rejected(editor,"SELECT a041.accept_typed(%s,%s,%s)",(ORG,ver,"0"*64))["sqlstate"]=="23514"
            assert success(editor,"SELECT a041.accept_typed(%s,%s,%s)",(ORG,ver,checksums[key]))[0]==checksums[key]
            dependencies=item.dependencies if override is None or key not in override else override[key]
            refs=[f"typed/{ids[dep]}" for dep in dependencies]
            components[key]=success(editor,"SELECT a041.stage_typed(%s,%s,%s)",(ORG,ver,refs))[0]
    return components,checksums


def seal(sessions,name,components):
    sql="SELECT a041.prepare_release(%s,%s,%s,%s)"
    with sessions.connect("editor") as editor:
        manifest=success(editor,sql,(ORG,CHANNEL,name,list(components)))[0]
    with sessions.connect("reviewer") as reviewer:
        reviewer.execute("SELECT a041.review_release(%s,%s,%s,%s)",(ORG,CHANNEL,name,manifest))
    return manifest


def decide_narrow(sessions,admin,rev,oracle):
    location="page {page} / table {table} / row {row}".format(**oracle["pool_document_locator"])
    admin.execute("""INSERT INTO r041.proof_anchor(organization,edition,checksum)
            SELECT organization,edition,digest FROM r041.evidence WHERE (organization,id)=(%s,'official-pool')""",(ORG,))
    admin.execute("""INSERT INTO r043.identity(organization,kind,source_key)
        SELECT organization,kind,subject FROM r042.revision WHERE (organization,id)=(%s,%s) ON CONFLICT DO NOTHING""",(ORG,rev))
    admin.execute("""INSERT INTO r042.pool_row_anchor
        SELECT organization,'official-pool',official_digest,subject,digest,%s,%s FROM r042.canonical
        WHERE (organization,id)=(%s,%s)""",(oracle["pool_places"],location,ORG,rev))
    admin.commit()
    with sessions.connect("reviewer") as reviewer:
        reviewer.execute("SELECT a041.attest_pool(%s,%s,%s,%s)",(ORG,rev,oracle["pool_places"],location))


def assign(sessions,admin,trial,ids,suffix,changed):
    taxonomy=[(key,fact) for key,fact in trial.facts.items() if key[0]=="taxonomy"]
    fixtures=[]
    approvals=[]
    for number,(subject,lines) in enumerate(trial.selected_plans.items()):
        content=("plan_content",subject)
        sample=next(r for _,r in lines if r["credits"] is not None)
        targets=[taxonomy[0]]
        if number==0:
            targets.append(taxonomy[1])
        for tax_key,tax in targets:
            cat=tax.body["categories"]
            chosen=cat[(number+int(changed)) % len(cat)]["code"]
            key=f"classification:{subject}:{tax.subject}"
            input_hash=success(admin,"""SELECT r041.digest(jsonb_build_array(source_key,label,hours,credits,control_forms))
                FROM r043.plan_item WHERE (organization,revision,source_key)=(%s,%s,%s)""",
                (ORG,ids[content],sample["external_key"]))[0]
            body=dict(external_key=key,content_revision=ids[content],plan_source_key=sample["external_key"],
                      taxonomy_revision=ids[tax_key],taxonomy_subject=tax.subject,category=chosen,
                      method="controlled-label-fixture",method_version="1",confidence=0.99,input_digest=input_hash)
            item=trial.put("classification",body,trial.facts[content].origin,[lines[0][0]],[content,tax_key])
            ids[(item.kind,item.subject)]=f"class-{len(fixtures)}-{suffix}"
            fixtures.append(item)
            if number!=1 or tax_key==taxonomy[1][0]:
                approvals.append((item,cat[3]["code"] if changed and number==0 and tax_key==taxonomy[0][0] else chosen))
    doc=f"classes-{suffix}"
    malformed=dict(fixtures[0].body,input_digest="0"*64)
    opposite=taxonomy[1][1].body["categories"][0]["code"]
    assert opposite not in {x["code"] for x in taxonomy[0][1].body["categories"]}
    cross=dict(fixtures[0].body,category=opposite)
    with sessions.connect("importer") as importer:
        put(importer,doc,FIXTURE_SOURCE,serialize([f.body for f in fixtures]+[malformed,cross]))
        provenance="experimental" if changed else "derived_experiment"
        first=fixtures[0]
        args=(ORG,"bad-class-"+suffix,"classification",doc,len(fixtures)+1,first.origin,first.lines,provenance)
        assert rejected(importer,EXTRACT,args)["sqlstate"]=="23514"
        assert rejected(importer,EXTRACT,(*args[:4],len(fixtures)+2,*args[5:]))["sqlstate"]=="23503"
        for slot,item in enumerate(fixtures,1):
            params=(ORG,ids[(item.kind,item.subject)],item.kind,doc,slot,item.origin,item.lines,provenance)
            assert success(importer,EXTRACT,params)[0]==item.subject
    with sessions.connect("reviewer") as reviewer:
        for item,code in approvals:
            reviewer.execute("SELECT a041.approve_classification(%s,%s,%s,'controlled editorial test')",
                             (ORG,ids[(item.kind,item.subject)],code))
    return {"high_confidence_needs_review":len(fixtures)-len(approvals),
            "approved":len(approvals),"cross_taxonomy_rejected":True,"mismatched_input_digest_rejected":True}


def load(sessions,admin,trial,suffix,oracle=None,*,override=None):
    changed=oracle is None
    ids={key:f"{kind}-{ix}-{suffix}" for ix,(kind,subject) in enumerate(trial.facts) for key in [(kind,subject)]}
    mapped=list(trial.facts.items())
    items=[]
    for key,entry in mapped:
        doc=deepcopy(entry.body)
        if entry.kind=="plan_content":
            doc["plan_revision"]=ids[entry.dependencies[0]]
        items.append(doc)
    with sessions.connect("importer") as importer:
        for name,(uri,body) in trial.documents.items():
            put(importer,name,uri,body)
        doc=f"normalized-{suffix}"
        put(importer,doc,FIXTURE_SOURCE,serialize(items))
        for index,(key,entry) in enumerate(mapped,1):
            ver=ids[key]
            origin=entry.origin
            evidence=doc if changed else origin
            if entry.kind in LEGACY:
                source= f"official-{entry.kind}" if not changed and f"official-{entry.kind}" in trial.documents else None
                assert extract(importer,entry.kind,ver,evidence,index if changed else entry.lines[0],
                               source,"experimental" if changed else "bundle")==entry.subject
            else:
                params=(ORG,ver,entry.kind,doc,index,origin,entry.lines,"experimental" if changed else "bundle")
                assert success(importer,EXTRACT,params)[0]==entry.subject
                if index==1:
                    assert success(importer,EXTRACT,params)[0]==entry.subject
                    assert rejected(importer,EXTRACT,(*params[:6],[0],params[-1]))["sqlstate"]=="23514"
    if oracle is not None:
        decide_narrow(sessions,admin,next(ids[key] for key in ids if key[0]=="pool"),oracle)
    classified=assign(sessions,admin,trial,ids,suffix,changed)
    components,digests=stage(sessions,trial.facts,ids,override=override)
    return Published(ids,digests,components,"",classified)


def synthetic_changes(trial):
    output=deepcopy(trial)
    first=next(key for key in output.facts if key[0]=="program")
    main=output.facts[first]
    old=main.body["department_key"]
    next_unit=next(key[1] for key in output.facts if key[0]=="unit" and key[1]!=old)
    main.body["name"]+=" – контроль истории"
    main.body["department_key"]=next_unit
    main.dependencies[1]=("unit",next_unit)
    delivery=output.facts[("org_edge","delivery:"+first[1])]
    delivery.body.update(target_key=next_unit,valid_period="[2026-01-01,2027-01-01)")
    delivery.dependencies[1]=("unit",next_unit)
    variant=next(f for (kind,_),f in output.facts.items() if kind=="implementation" and f.body["program"]==first[1])
    standard=output.facts["standard",variant.body["standard"]]
    standard.body.update(availability="known",label="Контрольный стандарт 2026",
                         document_edition="synthetic-standard-edition")
    output.documents["synthetic-standard-edition"]=(FIXTURE_SOURCE,b"Synthetic standard document for version checks only")
    other=deepcopy(variant.body)
    other["external_key"]+=":evening-control"
    other["form"]="вечерняя (контроль)"
    output.put("implementation",other,variant.origin,variant.lines,variant.dependencies)
    admission=next(f for k,f in output.facts.items() if k[0]=="rule")
    admission.body.update(effective_period="[2026-01-01,2027-01-01)",applicant_category_text="general",
      requirement_tree={"operator":"AND","children":[
          {"exam":{"exam_key":"mathematics","minimum_score":50}},
          {"operator":"OR","children":[{"exam":{"exam_key":"physics","minimum_score":60}},
                                        {"exam":{"exam_key":"informatics","minimum_score":70}}]},
          {"operator":"AT_LEAST","min_count":2,"children":[{"exam":{"exam_key":"reading","minimum_score":50}},
               {"exam":{"exam_key":"language","minimum_score":50}},{"exam":{"exam_key":"writing","minimum_score":50}}]}]},
      typed_exceptions=[dict(id="olympiad",target=[1],category="general",priority=1,
                        period="[2026-01-01,2027-01-01)",condition_key="eligible",waiver=True)],
      typed_achievements=[dict(id="portfolio",points=3)])
    for name in list(output.selected_plans)[:1]:
        detail=output.facts[("plan_content",name)]
        plan=output.facts[detail.dependencies[0]]
        plan.body["source_version"]="experimental-revision-2"
        rows=[deepcopy(row) for _,row in output.selected_plans[name]]
        targets=[r for r in rows if r["semester"]==1][:2]
        targets[0]["hours"]+=6
        targets[0]["control_forms"]=["Экз","КуР"]
        targets[1]["discipline"]=targets[0]["discipline"]
        first_key, second_key=(x["external_key"] for x in targets)
        output.documents["synthetic-items"]=(FIXTURE_SOURCE,serialize(rows))
        output.selected_plans[name]=list(enumerate(rows,1))
        detail.origin="synthetic-items"
        detail.lines=list(range(1,len(rows)+1))
        detail.body.update(plan_document_status="experimental_revision",
            blocks=[dict(code="technical",label="Контрольный блок")],
            choices=[dict(code="pick-one",block="technical",required_count=1)],
            assignments={k:dict(block="technical",choice_group="pick-one") for k in (first_key,second_key)})
    extra_origin=output.facts[("institution","university:bmstu")]
    output.put("institution",dict(external_key="university:joint-fixture",label="Второй вуз контрольного соглашения"),
               extra_origin.origin,extra_origin.lines)
    output.documents["joint-control-agreement"]=(FIXTURE_SOURCE,b"Synthetic signed-agreement surrogate for access tests only")
    variant.body["agreement_edition"]="joint-control-agreement"
    variant.body["parties"]=[dict(institution="university:bmstu",access_scope=ORG,role="awarding"),
                            dict(institution="university:joint-fixture",access_scope=PARTNER,role="delivering")]
    variant.dependencies+= [("institution","university:bmstu"),("institution","university:joint-fixture")]
    return output


def read(sessions,version,actor="reader"):
    with sessions.connect(actor) as reader:
        return success(reader,"SELECT a041.read_typed(%s,%s,0,100,'')",(ORG,version))[0]


def roundtrip_plan(packet,response):
    projected={i["subject"]:i["canonical"] for i in response["items"] if i["kind"]=="plan_content"}
    compare={"source_key":"external_key","label":"discipline","semester":"semester","course":"course",
       "hours":"hours","credits":"credits","source_control":"assessment_type","chair":"chair","weeks":"semester_weeks",
       "audited_hours":"audited_hours","semester_audited_hours":"audited_hours_semester","lectures":"lectures","labs":"labs",
       "practices":"practices","self_study":"self_study","total_hours":"total_hours","total_credits":"total_credits",
       "total_lectures":"total_lectures","total_labs":"total_labs","total_practices":"total_practices","total_self_study":"total_self_study"}
    result=[]
    for plan,rows in packet.selected_plans.items():
        doc=projected[plan]
        assert len(doc["items"])==len(rows)
        for actual,(line,source) in zip(doc["items"],rows,strict=True):
            for field,key in compare.items():
                assert actual[field]==source.get(key),(field,actual[field],source.get(key))
            assert actual["source_line"]==line
            assert actual["control_forms"]==source.get("control_forms", [source["assessment_type"]]
                                                       if source.get("assessment_type") is not None else None)
        result.append(dict(rows=len(rows),semesters=sorted({x["semester"] for x in doc["items"] if x["semester"] is not None}),
           null_semesters=sum(x["semester"] is None for x in doc["items"]),
           null_forms=sum(x["control_forms"] is None for x in doc["items"]),blocks=len(doc["blocks"] or []),
           choice_groups=len(doc["choices"] or []),document_status=doc["plan_document_status"]))
    return result


def denial(conn,sql,args,state="23514",reason=None):
    outcome=rejected(conn,sql,args)
    assert outcome["sqlstate"]==state,outcome
    if reason is not None:
        assert reason in outcome["message"],outcome
    return outcome["sqlstate"]


def case_component(sessions,revised,packet,kind,fixture,body,deps):
    item_origin=next(x for x in packet.facts.values() if x.kind==kind)
    record=deepcopy(item_origin)
    record.body=dict(body)
    record.dependencies=deps
    revision=f"case-{fixture}"
    key=(kind,record.subject)
    revisions=revised.ids | {key:revision}
    doc=f"source-{revision}"
    with sessions.connect("importer") as importer:
        put(importer,doc,FIXTURE_SOURCE,serialize([body]))
        assert success(importer,EXTRACT,(ORG,revision,kind,doc,1,record.origin,record.lines,"experimental"))[0]==record.subject
    components,_=stage(sessions,{key:record},revisions)
    return components[key]


def manifest_controls(sessions,packet,real,revised,synthetic):
    prepare="SELECT a041.prepare_release(%s,%s,%s,%s)"
    with sessions.connect("editor") as conn:
        institution=("institution","university:bmstu")
        subset=[v for k,v in real.components.items() if k!=institution]
        denial(conn,prepare,(ORG,CHANNEL,"missing-component",subset))
    plan_pairs=list(synthetic.selected_plans)
    subject=plan_pairs[0]
    detail=synthetic.facts["plan_content",subject]
    other=synthetic.facts["plan_content",plan_pairs[1]]
    altered=detail.body | {"plan_revision":revised.ids[other.dependencies[0]]}
    wrong=case_component(sessions,revised,synthetic,"plan_content","wrong-plan",altered,detail.dependencies)
    blend=[c for k,c in revised.components.items() if k!=("plan_content",subject) and
           not (k[0]=="classification" and subject in k[1])]
    blend+= [wrong]
    split_units=[key[1] for key in revised.components if key[0]=="unit"]
    with sessions.connect("editor") as conn:
        denial(conn,prepare,(ORG,CHANNEL,"wrong-plan-version",blend),reason="required typed dependency")
        assert rejected(conn,"UPDATE r042.plan SET edition='changed'")["sqlstate"]=="42501"
    dangling=case_component(sessions,revised,synthetic,"org_edge","wrong-endpoint",
             dict(external_key="invalid-link",subject_kind="unit",subject_key=split_units[0],
                  relation_kind="administrative_subordination",target_kind="unit",target_key="absent-unit",
                  valid_period="[2026-01-01,2027-01-01)"),[("unit",split_units[0]),("unit",split_units[1])])
    with sessions.connect("editor") as conn:
        denial(conn,prepare,(ORG,CHANNEL,"wrong-endpoint",[*revised.components.values(),dangling]),reason="required typed dependency")

    def edge(a,b,name,period):
        return case_component(sessions,revised,synthetic,"org_edge",name,
             dict(external_key=name,subject_kind="unit",subject_key=a,relation_kind="administrative_subordination",
             target_kind="unit",target_key=b,valid_period=period),[("unit",a),("unit",b)])

    a,b,c=split_units[:3]
    ab=edge(a,b,"one-edge","[2026-01-01,2026-02-01)")
    bc=edge(b,c,"second-edge","[2026-03-01,2026-04-01)")
    ca=edge(c,a,"non-concurrent-cycle","[2026-01-01,2026-04-01)")
    reverse=edge(b,a,"back-edge","[2026-01-15,2026-02-15)")
    parts=list(revised.components.values())
    seal(sessions,"disjoint-period-graph",parts+[ab,bc,ca])
    with sessions.connect("editor") as conn:
        denial(conn,prepare,(ORG,CHANNEL,"overlap-cycle",parts+[ab,reverse]),reason="administrative cycle")
    return {"incomplete_rejected":True,"wrong_exact_plan_revision_rejected":True,"dangling_reference_rejected":True,
            "overlapping_cycle_rejected":True,"path_without_simultaneous_cycle_accepted":True}


def concurrent_publish(cluster,sessions,admin,first,next_):
    result=[]
    connected=Event()
    reader_pids=[]
    statement="SELECT a041.activate(%s,%s,%s,%s)"

    def read_previous():
        try:
            with sessions.connect("reader") as reader:
                reader_pids.append(reader.info.backend_pid)
                connected.set()
                result.append(success(reader,"SELECT a041.read_typed(%s,%s)",(ORG,first))[0])
        except Exception as error:
            result.append(error)

    with sessions.connect("publisher") as publisher:
        success(publisher,statement,(ORG,CHANNEL,next_,"before-fault"))
        publisher.rollback()
        with sessions.connect("reader") as reader:
            assert success(reader,"SELECT a041.emit_release(%s,%s)",(ORG,CHANNEL))[0]==first
        assert success(admin,"SELECT count(*) FROM r041.release_event WHERE command='before-fault'")[0]==0
        success(publisher,statement,(ORG,CHANNEL,next_,"second"))
        worker=Thread(target=read_previous)
        worker.start()
        try:
            assert connected.wait(5)
            with cluster.connect(autocommit=True) as inspect:
                for _ in range(500):
                    if publisher.info.backend_pid in success(inspect,"SELECT pg_blocking_pids(%s)",(reader_pids[0],))[0]:
                        break
                    time.sleep(.01)
                else:
                    raise AssertionError("Reader did not wait for release lock")
            publisher.commit()
        finally:
            publisher.rollback()
            worker.join(10)
        assert not worker.is_alive() and result==[{"status":"stale"}],result
        denial(publisher,statement,(ORG,CHANNEL,first,"second"),state="P0001")
    return {"rolled_back_activation_left_no_event":True,"reader_waited_for_publisher":True,
            "reader_rejected_old_release_after_commit":True,"activation_key_conflict_rejected":True}


def grants(sessions,admin):
    admin.execute("""INSERT INTO r043.institution_scope VALUES
        (%s,'university:bmstu',%s),(%s,'university:joint-fixture',%s)""",(ORG,ORG,ORG,PARTNER))
    for name in ("lead_only","expired_party"):
        sessions.grant_actor(admin,name,"reader","read",ORG)
    sessions.grant_actor(admin,"partner_only","reader","read",PARTNER)
    sessions.grant_actor(admin,"unrelated","reader","read","foreign")
    admin.execute("""INSERT INTO r041.access(actor,organization,capability) VALUES
          ('test041_reader',%s,'read')""",(PARTNER,))
    admin.execute("""INSERT INTO r041.access(actor,organization,capability,validity) VALUES
          ('test041_expired_party',%s,'read',tstzrange(clock_timestamp()-interval '2 hours',
          clock_timestamp()-interval '1 hour'))""",(PARTNER,))
    admin.commit()


def transport(cluster,sessions,admin,first,next_):
    from http_delivery042 import get, pooled, request, row_token, serve
    pool=pooled(cluster,admin)
    tokens={name:row_token(admin,sessions.credentials[name][0])
            for name in ("reader","lead_only","expired_party","partner_only","unrelated")}
    admin.commit()
    with serve(pool) as server:
        allowed,etag,body=get(server,tokens["reader"],"/catalog?limit=100",next_)
        assert allowed==200 and len(body["items"])>=55 and etag is not None
        assert get(server,tokens["reader"],"/search?term="+quote("контроль"),next_)[0]==200
        assert get(server,tokens["reader"],"/export",first)[0]==409
        blocked={}
        for name in ("lead_only","expired_party","partner_only","unrelated"):
            status,_,packet=get(server,tokens[name],"/catalog",next_)
            assert status==403 and packet=={"status":"denied"}
            with sessions.connect(name) as conn:
                denial(conn,"SELECT a041.read_typed(%s,%s)",(ORG,next_),state="42501")
                denial(conn,"SELECT a041.emit_release(%s,'academic')",(ORG,),state="42501")
                denial(conn,"SELECT a041.deliver(%s,'academic',%s,'export')",(ORG,next_),state="42501")
            blocked[name]=status
        held, proceed=Event(), Event()

        def pause_stream():
            held.set()
            assert proceed.wait(8)

        server.after_chunk=pause_stream
        stream, response=request(server,tokens["reader"],"/stream",next_)
        try:
            assert response.status==200 and json.loads(response.readline())["status"]=="item"
            assert held.wait(5)
            admin.execute("DELETE FROM r041.access WHERE actor='test041_reader' AND organization=%s",(PARTNER,))
            admin.commit()
            proceed.set()
            assert [json.loads(x) for x in response.read().splitlines()]==[{"status":"denied"}]
        finally:
            proceed.set()
            stream.close()
        denied_after,_,body=get(server,tokens["reader"],"/catalog?limit=100",next_,etag=etag)
        assert denied_after==403 and body=={"status":"denied"}
        assert get(server,tokens["reader"],"/export",next_)[0]==403
    pool.close()
    admin.execute("INSERT INTO r041.access(actor,organization,capability) VALUES ('test041_reader',%s,'read')",(PARTNER,))
    admin.commit()
    return {"combined_parties_received_catalog":True,"denied":blocked,
            "stale_export_denied":True,"cached_and_export_denied_after_partner_revoke":True,
            "stream_stopped_after_first_frame_on_partner_revoke":True}


def review_race(sessions,admin,packet):
    import psycopg
    sessions.grant_actor(admin,"review_peer","review","review",ORG)
    admin.commit()
    root=packet.facts["institution","university:bmstu"]
    body=root.body | {"label":"Контроль конкурирующего решения"}
    revision="editorial-review-race"
    with sessions.connect("importer") as importer:
        put(importer,revision,FIXTURE_SOURCE,serialize([body]))
        success(importer,EXTRACT,(ORG,revision,"institution",revision,1,root.origin,root.lines,"experimental"))
    with sessions.connect("reviewer") as conn:
        checksum=success(conn,"SELECT a041.inspect_typed(%s,%s)",(ORG,revision))[0]["digest"]
    barrier=Barrier(2)

    def contender(role):
        try:
            with sessions.connect(role) as conn:
                barrier.wait(timeout=8)
                success(conn,"SELECT a041.review_typed(%s,%s,%s,%s)",(ORG,revision,checksum,role))
            return "accepted"
        except psycopg.Error as error:
            return error.sqlstate

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes=sorted(workers.map(contender,("reviewer","review_peer")))
    assert outcomes==["P0001","accepted"]
    assert success(admin,"SELECT count(*) FROM r042.review WHERE revision=%s",(revision,))[0]==1
    return {"concurrent_review_results":outcomes,"recorded_review_count":1}


def compare_programs(sessions,version):
    with sessions.connect("reader") as conn:
        actual=success(conn,"SELECT a041.academic_comparison(%s,%s)",(ORG,version))[0]
    assert actual["status"]=="ok" and actual["coverage"]=="reviewed_rows_only"
    stats=actual["statistics"]
    assert {row["taxonomy_key"] for row in stats}=={"bmstu-subject-domain-16","taxonomy-22"}
    assert len({row["program"] for row in stats})>=2
    assert sum(row["reviewed_occurrences"] for row in stats)==3
    return stats


def legacy_controls(sessions,packet,version):
    pool=next(key[1] for key in packet.facts if key[0]=="pool")
    rule=next(key[1] for key in packet.facts if key[0]=="rule")
    with sessions.connect("reader") as conn:
        oracle=success(conn,"SELECT a041.narrow_pool(%s,%s,%s)",(ORG,version,pool))[0]
        assert oracle["value"]==2 and oracle["status"]=="exact"
        assert success(conn,"SELECT a041.narrow_pool(%s,%s,'all-pools')",(ORG,version))[0]["status"]=="indeterminate"
        threshold=success(conn,"SELECT a041.evaluate_typed_rule(%s,%s,%s,'2026-06-01','general','{}','{}','{}')",
                          (ORG,version,rule))[0]
        assert threshold["status"]=="unknown"
    return {"official_single_pool_places":2,"all_pools":"indeterminate",
            "rule_applicability_remains_unknown":True}


def related_sources():
    from universities import read_itmo,read_pdfs
    from universities041 import test_sources
    sha,cells,checks=read_itmo()
    pdfs=read_pdfs()
    with isolated() as cluster:
        etu=test_sources(cluster)
    return {"itmo_current_sha256":sha,"itmo_cells_checked":len(cells),"itmo_fixture_matches":sum(checks),
            "urfu_document_sha256":pdfs["urfu_sha256"],"urfu_workload_hours":pdfs["urfu_workload_hours"],
            "etu":etu,"scope":"comparison of public observations, not a released multi-university corpus"}


def main():
    packet,oracle,summary=inputs()
    revised_packet=synthetic_changes(packet)
    with isolated() as cluster,cluster.connect() as control:
        deploy_runtime(control)
        sessions=Sessions(cluster,control,[ORG,PARTNER,"foreign"])
        config(control,packet)
        grants(sessions,control)
        real=load(sessions,control,packet,"real",oracle)
        started=time.perf_counter()
        real.manifest=seal(sessions,"public-core",real.components.values())
        review_seconds=time.perf_counter()-started
        activate(sessions,"public-core","first")
        assert read(sessions,"public-core")=={"status":"not_ready"}
        project(sessions,"first")
        started=time.perf_counter()
        before=read(sessions,"public-core")
        catalog_seconds=time.perf_counter()-started
        with sessions.connect("reader") as reader:
            reader.execute("SET LOCAL DateStyle TO 'SQL, DMY'")
            reader.execute("SET LOCAL TIME ZONE 'America/Los_Angeles'")
            assert success(reader,"SELECT a041.read_typed(%s,'public-core',0,100,'')",(ORG,))[0]==before
        assert before["status"]=="ok" and len(before["items"])==len(real.components)
        assert any(x["kind"]=="org_edge" and x["canonical"]["relation_kind"]=="administrative_subordination"
                   and x["canonical"]["target_key"] is None for x in before["items"])
        exposed_profiles=[x for x in before["items"] if x["kind"]=="profile" and x["canonical"]["code"]=="12.03.04"]
        assert len({x["identity"] for x in exposed_profiles})>=2
        assert max(len(x["canonical"]["units"]) for x in before["items"] if x["kind"]=="offering")==3
        first_comparison=compare_programs(sessions,"public-core")
        first_plans=roundtrip_plan(packet,before)
        seat=legacy_controls(sessions,packet,"public-core")
        editorial=review_race(sessions,control,packet)
        from contract042 import extensions
        def component(kind):
            return next(ref for (family,_),ref in real.components.items() if family==kind)
        typed_extensions=extensions(sessions,control,component("program"),component("plan"),component("pool"))
        knowledge_before=success(control,"SELECT clock_timestamp()")[0]
        revised=load(sessions,control,revised_packet,"change")
        revised.manifest=seal(sessions,"changed-core",revised.components.values())
        assert revised.manifest!=real.manifest
        manifest=manifest_controls(sessions,packet,real,revised,revised_packet)
        concurrent=concurrent_publish(cluster,sessions,control,"public-core","changed-core")
        assert read(sessions,"changed-core")=={"status":"not_ready"}
        project(sessions,"second")
        after=read(sessions,"changed-core")
        second_comparison=compare_programs(sessions,"changed-core")
        rule=next(key[1] for key in revised_packet.facts if key[0]=="rule")
        with sessions.connect("reader") as reader:
            sql="SELECT a041.evaluate_typed_rule(%s,%s,%s,'2026-07-01','general',%s::jsonb,%s::jsonb,ARRAY['portfolio'])"
            grades=json.dumps(dict(mathematics=49,physics=62,informatics=10,reading=51,language=59,writing=10))
            for condition, expected in (('{"eligible":true}',"pass"),('{"eligible":false}',"fail"),('{}',"unknown")):
                outcome=success(reader,sql,(ORG,"changed-core",rule,grades,condition))[0]
                assert (outcome["status"],outcome["achievement_points"])==(expected,3)
        seat["scoped_synthetic_rule_states"]=["pass","fail","unknown"]
        assert first_comparison!=second_comparison
        assert any(x["kind"]=="classification" and x["canonical"]["review_status"]=="approved"
                   and x["canonical"]["approved_category"]!=x["canonical"]["proposed_category"] for x in after["items"])
        second_plans=roundtrip_plan(revised_packet,after)
        changed_detail=next(x for x in after["items"] if x["kind"]=="plan_content" and x["canonical"]["choices"])
        targets=[x for x in changed_detail["canonical"]["items"] if x["choice_group"]=="pick-one"]
        assert len(targets)==2 and len({(x["label"],x["semester"]) for x in targets})==1
        assert success(control,"""SELECT count(DISTINCT discipline) FROM r043.plan_item
            WHERE (organization,revision,choice_group)=(%s,%s,'pick-one')""",
            (ORG,changed_detail["revision"]))[0]==2
        assert any(x["control_forms"]==["Экз","КуР"] for x in targets)
        verified_standard=next(x for x in after["items"] if x["kind"]=="standard" and x["canonical"]["availability"]=="known")
        assert verified_standard["canonical"]["document_edition"]=="synthetic-standard-edition"
        authority=transport(cluster,sessions,control,"public-core","changed-core")
        with sessions.connect("reader") as reader:
            historic="SELECT a041.historical_academic(%s,%s,%s,%s)"
            old=success(reader,historic,(ORG,"public-core",knowledge_before,None))[0]
            assert old["manifest"]==real.manifest and old["status"]=="ok"
            assert success(reader,historic,(ORG,"changed-core",knowledge_before,None))[0]=={"status":"unknown"}
            known_now=success(control,"SELECT clock_timestamp()")[0]
            in_term=success(reader,historic,(ORG,"changed-core",known_now,"2026-07-01"))[0]
            assert [x["kind"] for x in in_term["items"]]==["org_edge"]
            for outside in ("2025-12-31","2027-01-01"):
                assert success(reader,historic,(ORG,"changed-core",known_now,outside))[0]=={"status":"unknown"}
            prev_programs={x["subject"]:x for x in before["items"] if x["kind"]=="program"}
            next_programs={x["subject"]:x for x in after["items"] if x["kind"]=="program"}
            assert set(prev_programs)==set(next_programs)
            assert all(prev_programs[key]["identity"]==v["identity"] for key,v in next_programs.items())
            assert sum(v["canonical"]!=next_programs[key]["canonical"] for key,v in prev_programs.items())==1
            edition={x["subject"]:x["canonical"]["edition"] for x in before["items"] if x["kind"]=="plan"}
            assert all(v is None for v in edition.values())
        with sessions.connect("reviewer") as reviewer:
            reviewer.execute("SELECT a041.revoke_release(%s,%s,'changed-core')",(ORG,CHANNEL))
        assert read(sessions,"changed-core")=={"status":"stale"}
        activate(sessions,"public-core","restore")
        project(sessions,"restore")
        assert read(sessions,"public-core")==before
        assert success(control,"SELECT count(*) FROM r041.fact_version")[0]==0
        result={"fixture_base":SOURCE_REVISION,"academic_data":summary,"first_release":{
            "components":Counter(x["kind"] for x in before["items"]),
            "manifest":real.manifest,"plans":first_plans,"classification":real.classification_controls,
            "prepare_and_review_seconds":review_seconds,"catalog_seconds":catalog_seconds,"session_settings_parity":True,
            "comparison":first_comparison},"revision_release":{
            "components":Counter(x["kind"] for x in after["items"]),
            "manifest":revised.manifest,"plans":second_plans,"classification":revised.classification_controls,
            "comparison":second_comparison,"stable_program_uuids":True,"historical_valid_period_half_open":True,
            "changed_release_hidden_at_previous_knowledge":True,"revocation_rollback_parity":True,
            "duplicate_named_occurrences_retained":True,"multiple_control_forms_retained":True,
            "synthetic_standard_references_document":True},
            "manifest_controls":manifest,"concurrency":concurrent | editorial,"sides":authority,"seat_and_rule":seat,
            "typed_extensions":typed_extensions,
            "universal_fact_version_rows":0}
    result["related_public_sources"]=related_sources()
    (STAGE/"raw-results/core043.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",
                                                encoding="utf-8",newline="\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
