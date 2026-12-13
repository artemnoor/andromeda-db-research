from pathlib import Path
src=Path('code/search.py').read_text(encoding='utf8')
src=src.replace("['U19','U16']","['U02','U23']").replace("'questions.txt'","'new_questions.txt'").replace("out('search'","out('retest/search'")
exec(compile(src,'frozen_search','exec'))
excluded=[]
for year in range(2070,2100):
 for school in O.values():
  question=school['name']+' '+str(year)
  assert eligible(question)==[]
  excluded.append(question)
out('retest/excluded',excluded)
