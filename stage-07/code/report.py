from metrics import *
from collections import Counter
import gzip
def write(name,s):
 title,rest=s.split('\n',1)
 Path(name).write_bytes((title+'\n\n> Первая серия, этап 7.1. [Повторные проверки и изменения выводов](retest.md) · [Актуальные 48 статусов](current.csv)\n'+rest).encode('utf8'))
def lines(n):return Path('notes/'+n+'.txt').read_text(encoding='utf8').splitlines()
def table(head,rows):
 def row(r):return '| '+' | '.join(str(v).replace('|','&#124;').replace('\n',' ') for v in r)+' |\n'
 return '\n'+row(head)+row(['---']*len(head))+''.join(row(r) for r in rows)+'\n'
def hashfile(p):return digest(Path(p).read_bytes())
def link(k):return 'raw/'+k+'.json'
codes='ingest links domain domain domain domain domain concurrency updates rights restore evolve concurrency ingest extract search load7 evolve cost7 links editor_test'.split()
extra={'H17.2':'indices','H17.3':'indices'}
tags={'+':'Подтверждена на наборе','-':'Опровергнута на наборе','?':'Недостаточно данных'}
sc={'+':'Пройдено на стенде','~':'Частично','−':'Не измерено','!':'Порог нарушен'}
d=calc();fmt={k:trio(v).replace('.',',') for k,v in d.items()}
H=csvread(I/'hypotheses.csv');T=csvread(I/'checks.csv');E=csvread(I/'experiments.csv')
verdicts={}
for row in lines('verdicts'):
 id,tag,file,fact,limit=row.split('|');verdicts[id]=tag,file,fact.format(**fmt),limit
assert len(verdicts)==len(H)==48
mapping={}
for row in lines('scenarios'):
 ids,tag,file,info=row.split('|')
 for id in ids.split():
  assert id not in mapping
  mapping[id]=(sc[tag],file,info)
assert set(mapping)=={r['ID'] for r in T} and len(mapping)==87
cases=[]
for t in T:
 k=t['ID'];tag,f,reason=mapping[k];assert Path(link(f)).is_file()
 cases.append({**{x:t[x] for x in ['ID','Класс','Тема','Вход или действие','Условие приёмки']},'Статус':tag,'Наблюдение':reason,'Основной файл':link(f)})
csvwrite('checks7.csv',cases)
write('checks.md','# Проверки этапа 7\n\nСтатус относится к указанному локальному тесту. Один сценарий может использовать несколько программ. Столбец последнего файла указывает основной результат. [Скачать реестр](checks7.csv).\n'+table(['ID','Класс','Условие','Результат','Наблюдение'],[(r['ID'],r['Класс'],r['Условие приёмки'],'['+r['Статус']+']('+r['Основной файл']+')',r['Наблюдение']) for r in cases]))
inputs={str(p.as_posix()):hashfile(p) for p in sorted(I.glob('*')) if p.is_file()}
dump('inputs.json',inputs)
signature=digest(enc(inputs));rows=[];details=[];summary=[]
for h,e in zip(H,E):
 id=h['Гипотеза'];assert id==e['Гипотеза']
 k=h['Класс'];tag,f,obs,lim=verdicts[id]
 code=extra.get(id,codes[int(k[1:])-1])
 assert Path(link(f)).is_file() and Path('code/'+code+'.py').is_file()
 e.update({'Статус':tags[tag],'Стенд и ревизия':'S7.1 / code/'+code+'.py','Вход и SHA-256':'inputs.json / '+signature,'Повтор':'Серия в '+link(f),'Контроль':h['Контроль класса'],'Результат':obs,'Единица':'Указана у каждого значения','Критерии приёмки':h['Приёмка этапа 3'],'Контрпример':lim,'Доказательство':link(f)+' / '+hashfile(link(f)),'Вывод':tags[tag]})
 rows.append(e)
 summary.append([f'[{id}](experiments.md#{id.lower().replace(".","-")})',h['Название'],tags[tag],obs])
 details.append(f"""<a id="{id.lower().replace('.','-')}"></a>
## {id} · {h['Название']}

**{tags[tag]}.** {obs}

**Предел вывода.** {lim}

**Прогноз до опыта.** {h['Прогноз этапа 6']}

**План контроля.** {h['Контроль класса']}

**Критерий класса {k}.** {h['Приёмка этапа 3']}

**Связанные проверки** {h['Проверки']}. [Фактический охват](checks.md) · [Программа](code/{code}.py) · [Первичные данные]({link(f)}) · [Метрики](measurements.md)

""")
csvwrite('experiments.csv',rows)
write('experiments.md','# 48 экспериментов и границы выводов\n\n[Сводка](report.md) · [CSV](experiments.csv) · [Исходные гипотезы](input/hypotheses.csv)\n\nКонтроль и критерии приведены по плану этапа 6. Фактические упрощения отражены в пределах вывода и [методике](METHOD.md). Диапазон в скобках показывает минимум и максимум, перед ним стоит медиана. Плюс у выигрыша означает сокращение затрат или задержки.\n\n'+''.join(details))
series=[]
for mode in ['flat','skew']:
 for side in 'AP':
  for n in (1,8,32):
   for j in range(1,7):
    file=f'{mode}/{side}_{n}_{j}';v=raw(file)
    series.append(dict(profile=mode,variant=side,clients=n,repeat=j,n=v['n'],errors=v['errors'],qps=round(v['throughput'],3),**{op:stats['95'] for op,stats in v['op'].items()},raw_file=link(file)))
assert len(series)==72 and sum(r['n'] for r in series)==432000
csvwrite('stress.csv',series)
tests=[]
for folder in ['pilot','recheck']:
 for p in sorted((R/folder).glob('*.json')):
  t=get(p);tests.append(t)
limits={k:2*median(r['stats'][k]['p95'] for r in tests if r['name'].startswith('A_100_20_')) for k in ['card','search','compare']}
pilot=[]
for t in tests:
 name=t['name'];lim=dict(card=300,search=500,compare=800) if name.startswith('A_100_20_') else limits
 data=t['stats'];n=sum(v['n'] for v in data.values());ok=all(v['p95']<=lim[k] and v['errors']/v['n']<=.001 for k,v in data.items()) and n==int(name.split('_')[2])*300
 pilot.append([name,n,*[data[k]['p95'] for k in ['card','search','compare']],sum(v['errors'] for v in data.values()),'да' if ok else 'нет'])
assert len(pilot)>=9
other=next((x for x in pilot if x[0].endswith('_4')),None)
control='Дополнительная серия ещё идёт.' if other is None else 'В дополнительном запуске S16а без одновременного стресс-теста получены p95 '+', '.join(map(str,other[2:5]))+' мс. Этот запуск '+('прошёл' if other[-1]=='да' else 'не прошёл')+' проверку. Первый результат сохранён.'
m='# Первичные измерения\n\n[Отчёт](report.md) · [Таблица 72 нагрузочных прогонов](stress.csv) · [Проверки](checks.md)\n\n## S15 и S16\n\nВо всех строках схема А. После буквы A указаны число пакетов по 23 записи, запросы в секунду и номер повтора. На серию отведено 60 с прогрева и 300 с регистрации. Значения p95 в миллисекундах. Порог роста равен удвоенной медиане трёх базовых прогонов. Получены пределы '+', '.join(f'{k} {v:.4f}' for k,v in limits.items())+' мс. '+control+'\n'+table(['Серия','Запросов','Карточка','Поиск','Сравнение','Ошибки','В пределах'],pilot)
m+='## Сравнение трёх планов на 1 416 500 строках\n\nШесть пар по 6 000 операций на профиль и число соединений. A читает исходные строки. P читает проекцию, сохраняя исходные строки. Таблица P добавила 296 001 536 Б. Показаны медианы и диапазоны p95 по шести повторам. Проценты вычислены попарно до взятия медианы.\n'
def group(mode,n,side,k):return [r[k] for r in series if r['profile']==mode and r['clients']==n and r['variant']==side]
m+=table(['Выбор','Соединений','A, мс','P, мс','Выигрыш, %','Ошибки'],[(mode,n,trio(group(mode,n,'A','3plans')),trio(group(mode,n,'P','3plans')),fmt[mode+str(n)],sum(group(mode,n,'A','errors')+group(mode,n,'P','errors'))) for mode in ('flat','skew') for n in (1,8,32)])
m+='## S17. Расход ресурсов\n\nМедианы трёх повторов. Время CPU включает клиент и серверный процесс. Ноль может означать недостаточную точность таймера. Прирост размера таблиц с индексами не равен полной стоимости 30 дней хранения. Показатель WAL на общем стенде включает параллельную запись. Внешних вызовов для загрузки не было. Труд, тарифы, резервное хранение и денежное сравнение неизвестны.\n'
cost=raw('cost')
m+=table(['Схема','Пакетов','Операция','Принято','мс','CPU мс','WAL Б','Рост Б'],[[s,n,a]+[round(median(r[k] for r in cost if (r['side'],r['packages'],r['action'])==(s,n,a)),3) for k in ('changed','ms','cpu_ms','wal','physical_growth')] for s in 'AB' for n in (1,10) for a in ('first','repeat','change')])
m+='## Поиск и извлечение\n\nВ строке unknown показано число нежелательных выдач хотя бы одного кандидата, а не число правильных ответов. Для прямых вопросов учитывается первая позиция, для перефразировок — первая тройка. В группе free после приведения словоформ и синонимов осталось 16 вопросов без пересечений. На них BM25 дал 0 попаданий, E5 дал 10, объединение дало 8. Метки вопросов подготовлены автором теста на известных документах.\n'+table(['Группа','Всего','Подстроки','BM25','E5','Слияние'],[[k,n]+[raw('search')['scores'][k][x] for x in ('substring','lex','e5','mixed')] for k,n in [('direct',12),('paraphrase',4),('exact',25),('shared',25),('free',25),('unknown',25)]])
llm=raw('llm')['examples'];assert len(llm)==300
m+='\nНиже приведено число верных решений, включая обоснованные отказы. В каждом положении сноски 100 экземпляров одних и тех же документов. Для правильных чисел знаменатель равен 270, так как в 30 экземплярах сноски нет. Отсутствие сноски и её намеренная подмена проверяют разные ошибки.\n'+table(['Извлечение','Начало','Середина','Конец','Верных чисел','Ошибочных чисел'],[[k]+[sum(r[k]==r['gold'] and r['position']==j for r in llm) for j in range(3)]+[sum(r[k] is not None and (r[k]==r['gold'])==z for r in llm) for z in [True,False]] for k in ['single','dual','sequential','parser']])
m+='## Все парные сравнения\n\nВ первой строке рост затрат, в строке с очередью прирост производительности. В остальных строках процент сокращения времени, отрицательный знак означает замедление. Для размеров и действий указаны абсолютные величины. Списки соответствуют порядку запусков.\n'
labels=['Импорт связей, рост %','История, Б','Обратный указатель','Пропускная способность, рост %','Пересборка 1%','Кэш прав','Чтение с одним индексом','Числовые ключи','Блокировка записи','Старое представление','Обход в ширину','Кэш путей','Действия A, B, C']
m+=table(['Показатель','Значения'],[[label,', '.join(str(round(x,3)) for x in v)] for label,v in zip(labels,d.values())])
write('measurements.md',m)
counts=Counter(r['Статус'] for r in rows);tc=Counter(r['Статус'] for r in cases)
s=f"""# Андромеда · Этап 7. Изолированные эксперименты

13 декабря 2026 года · [Методика и воспроизведение](METHOD.md) · [48 карточек](experiments.md) · [87 сценариев](checks.md) · [Замеры](measurements.md)

**21 класс проблем, 48 гипотез.** Варианты проверялись на локальных стендах с разной степенью полноты. Статус «подтверждена на наборе» относится к испытанному механизму и зафиксированному объёму. Для выбора архитектуры потребуются совместные испытания. Наличие результатов для семи этапов не означает приёмку всех требований.

"""+table(['Статус гипотезы','Количество'],counts.items())+table(['Статус сценария','Количество'],tc.items())+"""
## Что меняет решение

1. **История и восстановление.** Копия без дополнительных событий во всех трёх сериях теряла последний выпуск. Восстановление с сохранённым журналом и повторная сборка из пакета вернули оба выпуска во всех шести опытах. Для следующего этапа стоит сравнить зависимости этих способов от хранения документов и версий правил.
2. **Индексы и чтение.** Вставка без дублирующего индекса уменьшила WAL на 7,40%, числовые ключи сократили индексы на 11,82%. Оба результата ниже заданных целей. При 32 соединениях проекция иногда замедляла сравнение планов. Нужно проверить её цену при обновлениях и отзывах доступа.
3. **Поиск.** Словарь поднял результат с 1/4 до 4/4 на исходных перефразировках. На новых разрешимых вопросах E5 опередил слияние на один ответ. Любую выдачу кандидатов ещё нужно проверять на достаточность доказательства.
4. **Извлечение.** Согласие двух методов уменьшило число ошибочных допусков, но потеря полноты оказалась выше порога. Сохранить сверку фрагмента и проверку редактором. В журнале нет автоматических публикаций.
5. **Нагрузка.** В 72 тяжёлых запусках проверено 432 000 операций без расхождений. Отдельно в S16а один из трёх исходных прогонов вышел за предел роста по всем трём операциям. """+control+"""

## Что остаётся открытым

Для T45 и проверки качества сопоставлений нужны результаты независимой разметки. Для S17 нужны ставки и трудозатраты. Для S19 нужны пять редакторов. Подготовлены [локальная форма](editor.html) и [порядок проведения](METHOD.md). Первичная серия поиска и извлечения использует учебную разметку. Смешанная фоновая нагрузка на одном компьютере ограничивает перенос выводов о скорости.

## Журнал гипотез

[Скачать CSV](experiments.csv) · [Условия и фактические границы каждого опыта](experiments.md) · [Реестр сценариев CSV](checks7.csv)

"""+table(['ID','Вариант','Статус','Что измерено'],summary)
write('report.md',s);print(counts,tc,control)