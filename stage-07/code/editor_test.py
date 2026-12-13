from common7 import *
from playwright.sync_api import sync_playwright
folder=Path('output/playwright');folder.mkdir(exist_ok=True,parents=True)
logs=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True,args=['--disable-gpu','--disable-background-networking'])
 for arm,revoked,width in [('A',False,1240),('B',False,1240),('C',False,1240),('B',True,375),('C',True,375)]:
  page=b.new_page(viewport=dict(width=width,height=890))
  page.set_default_timeout(5000);errors=[]
  page.on('pageerror',lambda e: errors.append(str(e)))
  page.goto(Path('editor.html').resolve().as_uri())
  def click(t):page.get_by_role('button',name=t,exact=True).click()
  def state():return json.loads(page.evaluate("localStorage.getItem('andromeda7-v1')"))
  page.locator('#group').select_option(arm)
  click('Начать задание');click('Добавить совет')
  if arm=='A':page.locator('#unit').select_option(label='Факультет наук')
  page.locator('#name').fill('Совет факультета')
  page.get_by_role('button',name='Сохранить совет').evaluate('(b)=>{b.click(); b.click()}')
  assert len(state()['records'])==1
  if arm=='A':click('Перейти к списку событий');click('Форум')
  page.get_by_label('Клуб').uncheck();page.get_by_label('Совет факультета').check()
  if arm=='C':
   click('Проверить изменения')
   assert 'Библиотека' in page.locator('#pane').inner_text()
   page.screenshot(path=str(folder/f'preview{width}.png'),full_page=True)
   click('Исправить состав');page.get_by_label('Библиотека').check();click('Проверить изменения')
  if revoked:page.locator('summary').click();click('Отозвать право')
  click('Подтвердить' if arm=='C' else 'Применить')
  if revoked:
   assert 'Право' in page.locator('#msg').inner_text() and state()['current']==['Клуб','Библиотека']
  else:
   click('Открыть карточку повторно')
   page.reload()
   assert state()['current']==['Библиотека','Совет факультета'] and state()['stage']==8
  assert not errors and page.evaluate('document.documentElement.scrollWidth <= innerWidth')
  s=state();logs.append(dict(simulated=True,arm=arm,revoked=revoked,actions=sum(a['action']!='injected' for a in s['actions']),state=s))
  page.close()
 b.close()
out('editor',logs)