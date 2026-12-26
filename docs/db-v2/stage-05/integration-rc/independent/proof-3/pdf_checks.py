"""Spot checks read public source documents directly and compare against loaded values."""
from pathlib import Path
import pymupdf

def verify(folder,items):
    def page(pdf,number):
        return ' '.join(pdf[number-1].get_text().split())
    with pymupdf.open(Path(folder)/'adm-spb.pdf') as doc:
        assert '47 баллов' in page(doc,5)
        assert '09.03.04_03' in page(doc,6)
        assert 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ' in page(doc,51)
        assert 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ' in page(doc,68)
        assert 'Mathematics Русский язык для иностранных граждан Computer science' in page(doc,68)
        row=page(doc,59)
        assert 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ' in row
        _,first,second,third=row.split('09.03.04_03')
        assert 'ускоренная онлайн-программа' in first
        assert 'Информатика Физика Русский язык' in first
        assert '3 года' in second and 'соответствующего профиля' in second
        assert 'высшего образования' in third and 'онлайн-программа 2,5 года' in page(doc,60)
        for part in (second,third):
            assert 'Информационные технологии Элементы высшей математики Основы непрерывного образования' in part
    with pymupdf.open(Path(folder)/'adm-spb25.pdf') as doc:
        for i in [43,66]:
            assert 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ' in page(doc,i)
        assert 'Математика Физика или Информатика Русский язык' in page(doc,50)
        assert 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ' in page(doc,60)
        assert page(doc,60).count('Основы непрерывного образования Информационные технологии -')>=2
        assert 'Программная инженерия Математика Русский язык Информатика' in page(doc,69)
        for text in ['Основы непрерывного образования 50','Информационные технологии 45','Русский язык 50','Информатика 45','Физика 40','Математика 45','Элементы высшей математики 45']:
            assert text in page(doc,73)
    assert len(items)==9
    for x in items:
        k=x['id']
        r=x['route']
        assert r['study_form']==('очная' if k.startswith(('spb-se-','spb-foreign-')) else 'очно-заочная')
        assert r['duration_months']=={'spb-spo-2026':36,'spb-vo-2026':30}.get(k)
        assert r['delivery_mode']==('online' if k.startswith(('spb-spo-','spb-vo-','spb-online-')) else None)
        exams=x['admission'][0]['exams']
        if k.endswith('2026'):
            assert all(e['minimum']==47 for e in exams)
        if 'evening' in k:
            assert [(e['subject'],e['slot'],e['minimum']) for e in exams]==[('Основы непрерывного образования',1,50),('Информационные технологии',2,45)]
    print('PDF checks passed')
