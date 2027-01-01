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

from tempfile import TemporaryDirectory
import sys,pymupdf
from andromeda_db2.portal import PortalError
from andromeda_db2.catalog_intake import QuarantinedExtract

def exercise(s,cards):
    o=str(uuid4())
    s.provision([o])
    read=s.portal()
    imp,rev,ed=[s.portal(k) for k in ('importer','reviewer','curator')]
    with ExitStack() as stack:
        b=AcademicBinder(o,*[stack.enter_context(s.connect(k,autocommit=True)) for k in ('importer','reviewer','editor')],s.local['tokens'])
        head=None
        def put(label,rows,bound=False):
            nonlocal head
            try:
                batch=uuid4()
                x=imp.stage(o,batch,rows if bound else b.bind(rows))
                if x['issue']: result=x['issue']
                else:
                    rev.review(o,batch,x['sha256'],'Independent local audit')
                    head=ed.install(o,batch,head,uuid4())['release_id']
                    result='published'
            except QuarantinedExtract as exc:
                result=exc.receipt['issue']
            except PortalError as exc:
                result=exc.status_code
            print(label,result)
            return result
        if cards:
            assert put('SPbPU',cards)=='published'
            with s.connect() as conn:
                conn.execute('SET TRANSACTION READ ONLY')
                db={str(k):(form,n,mode) for k,form,n,mode in conn.execute('SELECT version_id,study_form,duration_months,delivery_mode FROM prg.implementation_version WHERE organization_id=%s',(o,))}
            for c in cards:
                x=read.program(c['id'])
                assert x['admission'][0]['exams']==c['admission'][0]['exams']
                assert x['route']==c['route']
                facts=db[x['implementation_version_id']]
                assert facts==tuple(c['route'][key] for key in ['study_form','duration_months','delivery_mode'])
                print(c['id'],*facts,x['route']['code'])
            print('programs',len({read.program(c['id'])['program_version_id'] for c in cards}))
            from pdf_checks import verify
            verify(sys.argv[2],[read.program(c['id']) for c in cards])
            return
        a,z=sample('a'),sample('z')
        ar,zr=b.bind([a,z])
        put('baseline',[ar,zr],True)
        base=head
        put('M1',[dict(ar,program_version_id=zr['program_version_id'],implementation_version_id=zr['implementation_version_id'])],True)
        assert read.program('a')['program_version_id']==ed.history('a',base)['program_version_id']==ar['program_version_id']
        put('M4',[dict(z,university='Другой вуз')])
        fresh=deepcopy(z)
        fresh['admission'][0]['source'].update(sha256='2'*64,observed_at='2026-04-04T00:00:00Z')
        fresh['admission'][0]['exams'][0]['minimum']=75
        put('M2 update',[fresh])
        put('M2 direct',[zr],True)
        put('M2 mixed',[dict(z,admission=z['admission']+fresh['admission'])])
        put('M2 gap',[dict(z,admission=[])])
        put('M2 late',[zr],True)
        bad=sample('q')
        bad['admission'][0]['exams'][0]['minimum']=123
        put('M5 invalid',[bad])
        put('M5 corrected',[dict(sample('q'),name='Обработка данных и анализ')])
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
            put('M3',bound,True)
        head=ed.revoke('q',head,uuid4())['release_id']
        put('alias',[dict(sample('q'),id='q-alias',name='Обработка данных и анализ')])
        # Fresh document in the main reference, older copy as admissions.
        new=deepcopy(a)
        new['source'].update(sha256='3'*64,observed_at='2026-05-04T00:00:00Z')
        new['admission'][0]['source']=a['source']
        put('cross-purpose',[new])
        # Same named source and time, conflicting content in another card of the same batch.
        u,v=sample('u'),sample('v')
        v['admission'][0]['source']['sha256']='5'*64
        v['admission'][0]['exams'][0]['minimum']=75
        put('two editions',[u,v])
        for card in ['a','u','v']:
            try:
                x=read.program(card)
                print(card,x['admission'][0]['exams'][0]['minimum'],[(j['source']['id'],j['source']['sha256'][0]) for j in [x]+x['admission']])
            except PortalError: pass

        # Identical exam apart from outer whitespace.
        w=sample('w')
        w['admission'].append(deepcopy(w['admission'][0]))
        w['admission'][1]['exams'][0].update(subject='Тест ',minimum=75)
        if put('trailing subject',[w])=='published':
            print('scores',[(j['exams'][0]['subject'].strip(),j['exams'][0]['minimum']) for j in read.program('w')['admission']])
        t=sample('d')
        t['route']=dict(scope='direction',name='Химия',program='chemical',code='04.03.01',study_form='очная',duration_months=None,delivery_mode=None)
        if put('direction mismatch',[t])=='published':
            res=read.program('d')
            print('directions',res['code'],res['direction'],res['route']['code'],res['route']['name'])
        dup=sample('k')
        dup['admission'][0]['source']['sha256']='6'*64
        put('historic collision',[dup])
        dup=sample('l')
        dup['admission'][0]['source']=dict(dup['source'],sha256='8'*64)
        put('same instant two purposes',[dup])
        from draft import check
        check(b,imp,o,put,read,sample,uuid4)

if __name__=='__main__':
    sys.path.insert(0,sys.argv[1])
    from prepare import polytechnic_rows
    spb=list(polytechnic_rows())
    print(version('andromeda-db2'),hashlib.sha256((config.PACKAGE_ROOT/'sql/0025_portal.sql').read_bytes()).hexdigest())
    for key,page in [('adm-spb',59),('adm-spb25',60)]:
        path=Path(sys.argv[2])/(key+'.pdf')
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        assert {c['source']['sha256'] for c in spb if c['source']['id']==key}=={digest}
        with pymupdf.open(path) as pdf:
            txt=' '.join(pdf[page-1].get_text().split())
            start=txt.index('09.03.04')
            print(key,digest,txt[max(0,start-130):start+530])
    with TemporaryDirectory(dir=Path.cwd()) as temp:
        for i,cards in enumerate([[],spb]):
            s=Sandbox(Path(temp)/str(i),creating=True)
            try:
                s.init_cluster()
                s.prepare_roles()
                s.verify()
                print(s.migrate())
                exercise(s,cards)
            finally: s.stop()
