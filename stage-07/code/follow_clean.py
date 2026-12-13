from pathlib import Path
src=Path('code/search.py').read_text(encoding='utf8')
src=src.replace("['U19','U16']","['U02','U23']").replace("'questions.txt'","'new_questions.txt'").replace("out('search'","out('retest/clean'")
fix={('free',0):'отбор будущих репортёров по авторским работам',('free',8):'получить ещё одну специальность в сфере ИТ',('free',13):'когда оспаривать оценку будущему архитектору',('free',16):'перечислить деньги за комнату в кампусе',('free',20):'сколько продолжается подготовка врача дневного отделения',('free',22):'зависимость второго предмета от потока медиков',('free',24):'что сдавать медикам на франкоязычном потоке',('exact',8):'Дальневосточный федеральный',('exact',12):'Кубанский предложения',('exact',20):'РУДН General',('exact',24):'31.05.01 позиция'}
src=src.replace('assert len(qs)==116',"""qs=qs[:16]+[(g,k,fix.get((g,i//4),q)) for i,(g,k,q) in enumerate(qs[16:])]
assert len(set(q for _,_,q in qs[16:]))==100
assert not {q for _,_,q in qs[16:]}.intersection(x['query'] for x in get('raw/search.json')['examples'])
for g,k,q in qs[16:]:
 if g in ('free','shared'):assert bool(set(tokens(q))&set(docs[list(O).index(k)]))==(g=='shared'),(k,q,set(tokens(q))&set(docs[list(O).index(k)]))
dump('raw/retest/clean_input.json',qs)""")
exec(compile(src,'frozen_clean','exec'))