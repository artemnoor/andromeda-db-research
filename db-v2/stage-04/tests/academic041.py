"""Check typed curriculum, joint-program scope, and saved results using role SQL API."""
import json
from pathlib import Path
import sys

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE/"validation"))
from cluster import isolated
from lab import rejected,success
from runtime041 import deploy_runtime,Sessions

ORG="academic-a"
OTHER="academic-b"


def run(cluster):
    with cluster.connect() as control:
        deploy_runtime(control)
        actors=Sessions(cluster,control,[ORG,OTHER])
        control.execute("""INSERT INTO r041.evidence(id,organization,edition,source_uri,payload)
            VALUES ('fixture-plan',%s,'plan-edition','https://example.test/plan',convert_to('synthetic plan','UTF8'))""",(ORG,))
        control.execute("""INSERT INTO r041.academic_program VALUES (%s,'math','01.03.02','Fixture A','bachelor'),
            (%s,'math','01.03.02','Fixture B','bachelor')""",(ORG,OTHER))
        control.execute("INSERT INTO r041.program_variant VALUES (%s,'math','main','full-time',48)",(ORG,))
        control.execute("INSERT INTO r041.curriculum_version VALUES (%s,'math','main','plan-v1',2026,'fixture-plan')",(ORG,))
        control.execute("""INSERT INTO r041.curriculum_item VALUES
             (%s,'math','main','plan-v1',1,1,'known',0,'academic_hour'),
             (%s,'math','main','plan-v1',2,2,'unknown',NULL,NULL)""",(ORG,ORG))
        control.execute("""INSERT INTO r041.joint_program VALUES
                ('agreement-a',%s,'math',%s,'fixture-plan','[2026-01-01,2027-01-01)')""",(ORG,OTHER))
        control.execute("""INSERT INTO r041.saved_guidance VALUES
            (%s,'own','test041_reader','fixture-1','branch-1',clock_timestamp()+interval '1 day',NULL),
            (%s,'expired','test041_reader','fixture-1','branch-1',clock_timestamp()-interval '1 day',NULL),
            (%s,'different-owner','test041_editor','fixture-1','branch-2',clock_timestamp()+interval '1 day',NULL)""",(ORG,ORG,ORG))
        control.commit()
        with actors.connect("reader") as reader:
            plan=success(reader,"SELECT a041.academic_plan(%s,'math','main',2026)",(ORG,))[0][0]
            assert plan["items"][0]["workload"]==0 and plan["items"][1]["workload"] is None
            assert success(reader,"SELECT a041.academic_plan(%s,'math','main',2027)",(ORG,))[0] is None
            forbidden=rejected(reader,"SELECT a041.joint_program(%s,'agreement-a','2026-06-01')",(ORG,))
            assert forbidden["sqlstate"]=="42501"
            assert success(reader,"SELECT a041.saved_guidance(%s,'own')",(ORG,))[0]["outcome"]=="branch-1"
            for ident in ("different-owner","expired"):
                assert success(reader,"SELECT a041.saved_guidance(%s,%s)",(ORG,ident))[0] is None
        control.execute("INSERT INTO r041.access(actor,organization,capability) VALUES ('test041_reader',%s,'read')",(OTHER,))
        control.execute("UPDATE r041.saved_guidance SET revoked_at=clock_timestamp() WHERE organization=%s AND id='own'",(ORG,))
        control.commit()
        with actors.connect("reader") as reader:
            joint=success(reader,"SELECT a041.joint_program(%s,'agreement-a','2026-06-01')",(ORG,))[0]
            assert joint=={"partner":OTHER,"program":"math","evidence":"fixture-plan"}
            assert success(reader,"SELECT a041.joint_program(%s,'agreement-a','2027-06-01')",(ORG,))[0] is None
            assert success(reader,"SELECT a041.saved_guidance(%s,'own')",(ORG,))[0] is None
    return {"same_national_code_in_two_organizations":True,"cohort_specific_curriculum":plan,
            "joint_program_single_scope_denial":True,"joint_program_two_grants":True,
            "joint_program_expired_hidden":True,"saved_guidance_subject_scope_expiry_revocation":True,
            "data_kind":"synthetic"}


if __name__=="__main__":
    with isolated() as cluster:
        output=run(cluster)
    (STAGE/"raw-results/academic041.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(output,indent=2))
