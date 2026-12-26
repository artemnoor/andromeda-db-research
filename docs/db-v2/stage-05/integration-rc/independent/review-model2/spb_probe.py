from pathlib import Path
from uuid import uuid4,uuid5,NAMESPACE_DNS
from andromeda_db2.sandbox import Sandbox
from andromeda_db2.catalog_intake import AcademicBinder
from contextlib import ExitStack
from hashlib import sha256
import sys,pymupdf
sys.path.insert(0,sys.argv[1])
from prepare import prepare
r=Path(sys.argv[2])
items=prepare(r/'raw',r/'holdout')['programs']
spb=[i for i in items if i['organization']=='spb']
print('counts',len(items),len(spb),sum(bool(i['admission']) for i in items))
for key,page in [('adm-spb',59),('adm-spb25',60)]:
    path=r/'campaigns'/(key+'.pdf')
    digest=sha256(path.read_bytes()).hexdigest()
    assert all(c['source']['sha256']==digest for c in spb if c['source']['id']==key)
    text=' '.join(pymupdf.open(path)[page-1].get_text().split())
    print(key,digest,len(text),text.find('09.03.04'),text.lower().find('очно-заоч'))
    index=text.find('09.03.04')
    if index>=0:print(text[max(0,index-120):index+360])
s=Sandbox(Path('spb-lab'),creating=True)
try:
    s.init_cluster()
    s.prepare_roles()
    print(s.migrate())
    o=str(uuid5(NAMESPACE_DNS,'rc.spb.andromeda.test'))
    s.provision([o])
    read=s.portal()
    imp,rev,ed=[s.portal(k) for k in ('importer','reviewer','curator')]
    with ExitStack() as stack:
        b=AcademicBinder(o,*[stack.enter_context(s.connect(k,autocommit=True)) for k in ('importer','reviewer','editor')],s.local['tokens'])
        bound=b.bind(spb)
        batch=uuid4()
        x=imp.stage(o,batch,bound)
        assert not x['issue']
        rev.review(o,batch,x['sha256'],'SPbPU route comparison')
        ed.install(o,batch,None,uuid4())
        selected=[read.program(k) for k in ('spb-online-2026','spb-spo-2026','spb-vo-2026')]
        print('program versions',len({x['program_version_id'] for x in selected}))
        with s.connect() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            print(conn.execute("""SELECT study_form_status,campus_state,count(*),count(duration_months),count(duration_text) FROM prg.implementation_version WHERE organization_id=%s GROUP BY 1,2""",(o,)).fetchall())
        print('public mode',sum('очная форма' in x['admission'][0]['statement'].lower() for x in selected))
finally:
    s.stop()
