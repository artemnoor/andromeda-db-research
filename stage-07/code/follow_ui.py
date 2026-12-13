from common7 import *
from playwright.sync_api import sync_playwright
logs=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True,args=['--disable-gpu','--disable-background-networking'])
 for w in [375,820,1280]:
  p=b.new_page(viewport=dict(width=w,height=900));p.set_default_timeout(3000)
  p.on('pageerror',lambda e: print(e));p.goto(Path('registry.html').resolve().as_uri())
  for k,v in zip(['kind','num','bool','edge'],['Пункт обмена','Свободные места','Платно','Курирует']):p.locator('#'+k).fill(v)
  p.locator('#spec button').click()
  for a,z in itertools.product(range(3),repeat=2):
   p.locator('#a').select_option(value=['Совет','Пункт обмена','Подразделение'][a]);p.locator('#z').select_option(value=['Совет','Пункт обмена','Подразделение'][z])
   p.locator('#submit').click()
   assert (p.locator('#status').inner_text()=='Сохранено')==((a,z)==(0,1)),(a,z,p.locator('#status').inner_text(),p.locator('#a').input_value(),p.locator('#z').input_value())
  p.reload();p.locator('#count').fill('0');p.locator('#paid').select_option('false');p.locator('#submit').click();p.reload()
  rows=json.loads(p.locator('#view').inner_text())['entries']
  assert len(rows)==2 and rows[0]['Платно']==rows[0]['Свободные места']==None and rows[1]['Платно'] is False and type(rows[1]['Свободные места']) is int and rows[1]['Свободные места']==0
  assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
  logs.append(dict(width=w,entries=rows,invalid_rejected=8,automated=True))
  p.close()
 b.close()
dump('raw/retest/registry.json',logs)
