from pathlib import Path
import math,csv,gzip,statistics as st,hashlib,json,collections,sys
D=Path('raw/retest')
def j(n):return json.loads((D/(n+'.json')).read_text(encoding='utf8'))
def read(n):
 with open(n,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def table(h,rows):
 def row(a):return '| '+' | '.join(str(x).replace('|','&#124;').replace('\n',' ') for x in a)+' |\n'
 return '\n'+row(h)+row(['---']*len(h))+''.join(map(row,rows))+'\n'
def save(name,body):
 if '--build' in sys.argv:Path(name).write_bytes(body.encode('utf8'))
 else:assert Path(name).read_bytes()==body.encode('utf8'),name
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
assert len(j('aggregate'))==500 and all(len(r[2])==3 for r in j('aggregate'))
assert sum(j('history')['bytes'].values())-j('history')['bytes']['snapshots7']==712704
assert len(j('history')['tests'])==600 and len(j('history')['release_hashes'])==101
assert all(val==(460000 if c==2026 and 3<=day<=9 and seen>=5 else 450000) for c,day,seen,val in j('history')['tests'])
assert all(a[1:] == ['review','manual' if i%2 else 'review'] for i,a in enumerate(j('exceptions')))
assert len(j('exceptions'))==200 and len(j('validator')['original'])==300
assert len(j('edges')['attempts'])==24 and sum(r[3]=='accepted' for r in j('edges')['attempts'])==6
assert all(r[3]!='accepted' for r in j('edges')['attempts'] if r[0]=='typed')
assert len(j('undo'))==300 and len(j('adapters')['tests'])==100 and len(j('types'))==500
assert len(j('layout'))==400 and len(j('editor'))==5 and all(r['invalid_rejected']==8 for r in j('registry'))
assert all(v[1]['winner'] and v[2]['winner'] is None for v in j('namespaces'))
assert j('sync')==dict(tested=100,mismatch=100,after=0,rollback=0)
assert all(202<=a<=206 and b==0 for a,b in j('conflicts')['counts'])
assert len(j('cost'))==18 and all(x['full']['digest']==x['delta']['digest'] for x in j('cost'))
assert len(j('routing_sensitivity'))==108
assert sum(x['hit'] for x in j('identity')['cases'])==150
q=j('clean')['examples'][16:]
prior=json.loads(Path('raw/search.json').read_text(encoding='utf8'))
assert len(set(x['query'] for x in q))==100 and not set(x['query'] for x in q)&set(x['query'] for x in prior['examples'])
assert all(bool(x['overlap'])==(x['group']=='shared') for x in q if x['group'] in ('shared','free'))
assert len(j('excluded'))==690
scores=[]
for k in ['exact','shared','free','unknown']:
 vals=[x for x in q if x['group']==k];assert len(vals)==25
 hits=[sum(bool(x[m]) if k=='unknown' else x['target'] in x[m][:1 if k=='exact' else 3] for x in vals) for m in ['substring','lex','e5','mixed']]
 scores.append([k,*hits])
assert scores[2][1:]==[3,0,16,14] and scores[1][1:]==[21,25,25,25]
def p95(vals):return sorted(vals)[math.ceil(.95*len(vals))-1]
loads=[]
for m in ['flat','skew']:
 for i in range(1,7):
  pair=[]
  for side in 'AP':
   name=f'{m}/{side}_32_{i}'
   with gzip.open(D/(name+'.csv.gz'),'rt') as f:rows=list(csv.DictReader(f))
   assert len(rows)==6000 and all(int(r['request'])==ix and r['status']=='ok' for ix,r in enumerate(rows))
   p=p95([float(r['ms']) for r in rows if r['operation']=='1'])
   assert j(name)['op']['3plans']['95']==p
   pair.append(p)
  loads.append([m,i,*pair,round(100*(1-pair[1]/pair[0]),2)])
assert len(j('precomputed')['trials'])==12
for t in j('precomputed')['trials']:
 assert min(map(len,t['times_ms']))==300
 assert 100*(1-p95(t['times_ms'][1])/p95(t['times_ms'][0]))>30
tags={'+':'Подтверждена на наборе','-':'Опровергнута на наборе','?':'Недостаточно данных'}
prev=read('experiments.csv');orig={x['Гипотеза']:x for x in prev}
spec=[s.split('|') for s in Path('notes/retest.txt').read_text(encoding='utf8').splitlines()]
assert len(spec)==22 and {s[0] for s in spec}=={k for k,x in orig.items() if x['Статус']==tags['?']}
result=[];md=[]
for id,tag,raw,script,detail in spec:
 item=orig[id];path=D/(raw+'.json');assert path.is_file()
 program='code/'+('editor_test' if script=='editor_test' else 'follow_'+script)+'.py'
 assert Path(program).is_file()
 item['Статус']=tags[tag];item['Результат']=detail;item['Доказательство']=path.as_posix();item['Стенд и ревизия']='7.2 / '+program
 md.append([id+' · '+item['Название'],tags[tag],detail,f'[Замеры]({path.as_posix()}) · [Код]({program})'])
for item in prev:
 result.append({k:item[k] for k in ['Гипотеза','Класс','Название','Прогноз','Статус','Результат','Стенд и ревизия','Доказательство']})
import io
o=io.StringIO(newline='');w=csv.DictWriter(o,fieldnames=result[0],delimiter=';',lineterminator='\n');w.writeheader();w.writerows(result)
save('current.csv','\ufeff'+o.getvalue())
counts=collections.Counter(x['Статус'] for x in result)
assert [counts[tags[t]] for t in '+-?']==[25,13,10]
report="""# Повторные испытания · Этап 7.2

[Текущий реестр 48 гипотез](current.csv) · [Первый прогон](report.md) · [Исходные критерии](input/hypotheses.csv) · [Код проверки](code/retest_report.py)

Из 22 ранее открытых гипотез **6 подтвердились в границах стенда, 6 получили отрицательный результат, 10 остаются открытыми**. Общий итог — **25 / 13 / 10**. Для остальных 26 гипотез сохранены выводы первой серии. Пороговые значения не менялись. Здесь учитываются варианты с указанными ограничениями, включая специально подобранные контрпримеры. Итог по отдельному механизму не заменяет приёмку всех 87 сценариев.

## Что изменить в проекте

1. **Остановить публикацию при неполном контексте.** Составные внешние ключи дополнить обязательностью полей. Дополнительные секции и исключения заголовка отправлять на разбор. Встречающийся в тексте код группы ещё не доказывает её применимость. [Сравнение обработчиков](raw/retest/validator.json).
2. **Связывать источник с издателем.** Два документа с одинаковыми номерами получили ложное общее происхождение. В неоднозначных случаях сохранять все варианты сопоставления, особенно при ничьей на границе пятёрки.
3. **Обновлять проекцию вместе с основной записью.** Ускорение чтения не компенсирует устаревшие ответы. В опыте с 100 правками синхронизация внутри транзакции устранила все расхождения. [Проба с одной правкой и откатом](raw/retest/projection.json).
4. **Отделить подготовку путей от времени запроса.** При 90% повторов заполнение кэша по запросу не давало стабильного выигрыша. Его [12 повторов](raw/retest/graph.json) сравниваются с заранее подготовленными путями. Стоимость построения и объём сериализации записаны отдельно. После отзыва используется обход с текущими правами.
5. **Проверять достаточность ответа.** На новых вопросах без совпадений слов векторный поиск выиграл, но вернул кандидатов для 24 из 25 заданий без ответа. Автоматически публиковать первый результат нельзя.

## Все 22 пересмотренных вывода
"""+table(['Гипотеза','Статус','Наблюдение и границы','Доказательства'],md)+"""
## Повторная нагрузка

Ещё 144 000 операций, шесть пар по каждому профилю, 32 соединения, 1 416 500 строк. Последовательность отличается от первой серии на 7 000 в начальном значении генератора. Каждый запрос сверялся с эталоном. Ошибок и несовпадений в потоке нет. Во время потока правки затрагивали другой объект. Устаревание проекции обнаружено отдельным тестом. С первой серией получено 708 000 измеренных операций нагрузки.

"""+table(['Профиль','Пара','p95 А, мс','p95 проекции, мс','Снижение, %'],loads)+"""
## Проверка переноса поиска

[Черновая выдача](raw/retest/search.json) сохранена. Перед итоговым подсчётом убраны повторы прежних вопросов и пересечения терминов в группе free. Алгоритмы, модель и словарь не менялись. [Итоговые вопросы](raw/retest/clean_input.json) составлены на тех же 23 документах. Это внутренняя проверка переноса формулировок без внешней разметки. В каждой строке по 25 случаев. Exact — первая позиция, shared и free — попадание в тройку, unknown — нежелательная выдача любого кандидата.

"""+table(['Группа','Подстроки','BM25','E5','Слияние'],scores)+"""
## Что ещё нужно измерить

- H01.1, H01.3, H08.2, H12.1, H13.2 и H14.2 требуют парного сравнения времени и фактических решений людей. Для них уже подготовлены тесты пар, разделения, конфликтов, свойств, словаря и макетов. Для T45 по-прежнему нужны два выпуска ранее не использованного вуза с независимой разметкой.
- H19.1 и H19.2 требуют реальных ставок и трудозатрат. В анализе чувствительности каждая строка задаёт число документов, число сложных случаев, относительные затраты на разбор и проверку, полную относительную стоимость и достижение экономии 20%. Это сценарный расчёт. Для 1% правок доля CPU в исходной стоимости должна быть не менее 34,4%, чтобы одна экономия CPU дала 30% общей экономии при неизменных прочих расходах.
- H21.1 и H21.2 требуют пяти участников. Скачать [форму S19](editor.html) и [форму регистрации](registry.html). Порядок испытаний указан в [методике](METHOD.md). Скрипт не выдаётся за участника.

## Воспроизведение

Из каталога stage-07 выполнить \`python code/verify_results.py\` и \`python code/retest_report.py\`. Достаточно стандартной библиотеки Python 3.11. Для повторной генерации файлов второй серии добавить к последней команде \`--build\`. Данные дополнительных испытаний находятся в [raw/retest](raw/retest/). Для запуска программ follow_* требуются зависимости и отдельный стенд из [методики](METHOD.md). Порядок запуска — follow_load, follow_core, follow_more, follow_target, follow_limits, follow_guards, follow_search, follow_clean, follow_ui, follow_undo. Каждая программа запускается из каталога stage-07. Сначала создайте raw/retest. Перед новым нагрузочным прогоном используйте чистый каталог замеров. Для повторного запуска editor_test сохраните новый editor.json отдельно в raw/retest.

[Хеши материалов второй серии](retest.sha256). Для проверки хешей используются байты опубликованных файлов. Реестр первой серии сохранён без изменения.
"""
save('retest.md',report)
files=sorted([p for p in D.rglob('*') if p.is_file()]+list(Path('code').glob('follow_*.py'))+[Path(t) for t in ['notes/retest.txt','input/new_questions.txt','code/retest_report.py','registry.html','retest.md','current.csv']])
save('retest.sha256',''.join(sha(p)+'  '+p.as_posix()+'\n' for p in files))
print('OK',len(files),counts,len(loads)*12000)