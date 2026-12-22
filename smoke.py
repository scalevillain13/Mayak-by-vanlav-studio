from playwright.sync_api import sync_playwright
from catalog import connect
with sync_playwright() as pw:
 b=pw.chromium.launch()
 p=b.new_page(viewport=dict(width=1366,height=850))
 p.set_default_timeout(6000)
 p.on('pageerror',lambda e: print(e))
 p.goto('http://127.0.0.1:5178')
 p.wait_for_selector('.row:not(.th)')
 p.screenshot(path='/tmp/mayak2.png')
 def click(s):
  with p.expect_response(lambda r:'/search?' in r.url):p.locator(s).first.click()
  p.wait_for_function("document.getElementById('rows').style.opacity==='1'")
 p.fill('#city','Казань')
 p.select_option('#niche','Автосервисы')
 click('#filters button')
 click('#chips button:nth-child(2)')
 print(p.locator('.row').nth(1).inner_text())
 with p.expect_download() as e:p.click('#export')
 data=e.value.path().read_text('utf-8-sig')
 assert 'Казань' in data and 'Автосервисы' in data
 print(len(data.splitlines()))
 key=p.evaluate('rows[0].id')
 with connect() as db:
  assert not db.execute('select * from notes where id=?',(key,)).fetchone()
 try:
  p.locator('.row b').first.click()
  p.select_option('#status','В работе')
  p.click("#mapFold summary")
  p.select_option('#ya','Не найдено')
  p.fill('#note','Проверка интерфейса')
  click('#card .primary')
  click('#nav button:nth-of-type(3)')
  click('#chips button:nth-child(7)')
  p.locator('.row b').first.click()
  assert p.input_value('#note')=='Проверка интерфейса'
  print('OK')
 finally:
  with connect() as db:db.execute('delete from notes where id=? and note=?',(key,'Проверка интерфейса'))
