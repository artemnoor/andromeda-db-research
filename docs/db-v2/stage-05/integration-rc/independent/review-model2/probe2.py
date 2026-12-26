from pathlib import Path
from uuid import uuid4
from andromeda_db2.sandbox import Sandbox
from andromeda_db2.catalog_intake import AcademicBinder
from andromeda_db2 import config
from contextlib import ExitStack
from copy import deepcopy
from importlib.metadata import version
import hashlib

def sample(key):
    source=dict(id='edition',url='https://example.test/plan',sha256='0'*64,observed_at='2026-03-29T01:30:00+02:00',locator='row 17')
    exam=dict(basis='СОО',funding=None,subject='Тест',slot=1,minimum=41,minimum_state='known',applicability='documented')
    return dict(id=key,organization='first',university='Вуз A',program='course-'+key,name='Обработка данных',code='01.03.02',campus='City '+key,level='bachelor',direction='Прикладная математика',cohort=2026,coverage='catalog',source=source,admission=[dict(year=2026,source=dict(source,id='rules'),statement='Test basis',exams=[exam])])

def exercise(s):
    o=str(uuid4())
    s.provision([o])
    read=s.portal()
    imp,rev,ed=[s.portal(k) for k in ('importer','reviewer','curator')]
    with ExitStack() as stack:
        b=AcademicBinder(o,*[stack.enter_context(s.connect(k,autocommit=True)) for k in ('importer','reviewer','editor')],s.local['tokens'])
        head=None
        def put(cards):
            nonlocal head
            batch=uuid4()
            x=imp.stage(o,batch,cards)
            if x['issue']: return x['issue']
            rev.review(o,batch,x['sha256'],'Synthetic fixture audit')
            head=ed.install(o,batch,head,uuid4())['release_id']
            return 'published'
        a,z=sample('a'),sample('z')
        ar,zr=b.bind([a,z])
        print('base',put([ar,zr]))
        base=head
        print('cross',put([dict(ar,program_version_id=zr['program_version_id'],implementation_version_id=zr['implementation_version_id'])]))
        x=read.program('a')
        print('cross version matches z',x['program_version_id']==read.program('z')['program_version_id'],x['program'],x['campus'])
        print('history still a',ed.history('a',base)['program_version_id']==ar['program_version_id'])
        print('owner',put(b.bind([dict(z,university='Другой вуз')])),'read',read.program('z')['university'])
        fresh=deepcopy(z)
        fresh['admission'][0]['source'].update(sha256='2'*64,observed_at='2026-04-04T00:00:00Z')
        fresh['admission'][0]['exams'][0]['minimum']=75
        print('fresh',put(b.bind([fresh])),read.program('z')['admission'][0]['exams'][0]['minimum'])
        try: print('direct',put([zr]))
        except Exception as e: print('direct',getattr(e,'status_code',type(e).__name__))
        print('mixed',put(b.bind([dict(z,admission=z['admission']+fresh['admission'])])),[ad['exams'][0]['minimum'] for ad in read.program('z')['admission']])
        print('gap',put(b.bind([dict(z,admission=[])])))
        print('late',put([zr]),read.program('z')['admission'][0]['exams'][0]['minimum'])
        bad=sample('q')
        bad['admission'][0]['exams'][0]['minimum']=123
        print('invalid exam',put(b.bind([bad])))
        print('corrected',put(b.bind([dict(sample('q'),name='Обработка данных и анализ')])))
        print('original title',put(b.bind([sample('q')])))

        with s.connect("editor",autocommit=True) as db:
            tok=s.local["tokens"]["editor"]
            entity=db.execute("SELECT portal.academic_binding(%s,%s,'program','rc:program:course-t')",(tok,o)).fetchone()[0]
            print('empty',entity is None)
            temp=sample('t')
            b.bind([dict(temp,id="t-other",cohort=2024,admission=[])])
            obs,dec=b.evidence(temp)
            entity=db.execute("SELECT portal.academic_binding(%s,%s,'program','rc:program:course-t')",(tok,o)).fetchone()[0]
            impl=db.execute("""SELECT prg.create_implementation(p_token=>%s,p_organization_id=>%s,p_program_id=>%s,p_admission_year=>2026,
            p_valid_from=>'2000-01-01'::date,p_valid_to=>'2001-01-01'::date,p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'rc:cohort:t')""",(tok,o,entity['entity_id'],obs,dec)).fetchone()[0]
            bound=b.bind([temp])
            print('expired',put(bound),read.program('t')['implementation_version_id']==impl['version_id'])
        head=ed.revoke('q',head,uuid4())['release_id']
        print('withdrawn alias',put(b.bind([dict(sample('q'),id='q-alias')])),read.program('q-alias')['program'])
if __name__=='__main__':
    print(hashlib.sha256((config.PACKAGE_ROOT/'sql/0025_portal.sql').read_bytes()).hexdigest())
    s=Sandbox(Path('lab2'),creating=not Path('lab2').exists())
    try:
        if s.pg.exists(): s.start()
        else:
            s.init_cluster()
            s.prepare_roles()
            print(s.migrate())
        exercise(s)
    except Exception as e:
        import traceback
        print(type(e).__name__,getattr(e,'sqlstate',None),getattr(e,'code',None),[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(e.__traceback__)])
    finally: s.stop()
