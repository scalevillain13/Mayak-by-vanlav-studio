from audit import fetch
from bs4 import BeautifulSoup
from catalog import connect
from concurrent.futures import ThreadPoolExecutor
import csv,json,re
with connect() as db:
 rows=list(db.execute("""select * from leads join tests using(site) where json_array_length(result,'$.flags')>0 and phone!='' group by site order by bad desc""".replace('bad desc',"json_array_length(result,'$.flags') desc")))
def match(r):
 try:
  body,_=fetch(r['site'])
  soup=BeautifulSoup(body,'html.parser')
  raw=re.sub('[^0-9]','',soup.get_text(' ',strip=True))
  phones=[re.sub('[^0-9]','',p)[-10:] for p in r['phone'].split(';')]
  found=next((x for x in phones if len(x)==10 and x in raw),None)
  if not found:return
  print(r['name'],str(soup.title)[:100])
  t=json.loads(r['result'])
  flags=' · '.join(t['flags'])
  topic='Удобно ли клиентам оформлять заявку с телефона?' if 'мобильных' in flags else 'Когда в последний раз обновляли сайт и проверяли путь до заявки?' if 'копирайт' in flags else 'Как измеряете, сколько посетителей сайта переходят к звонку?'
  return [r['name'],r['niche'],r['city'],r['site'],'8'+found,flags,topic,'https://www.openstreetmap.org/'+('node' if r['id'][0]=='n' else 'way')+'/'+r['id'][1:]]
 except Exception:return
with open('Первые лиды.csv','w',encoding='utf-8-sig') as f,ThreadPoolExecutor(4) as pool:
 w=csv.writer(f,delimiter=';')
 w.writerow(['Компания','Ниша','Город (примерно)','Сайт','Телефон совпал с текстом сайта','Что проверить вручную','Вопрос для разговора','Источник © OpenStreetMap ODbL'])
 for item in pool.map(match,rows):
  if item:w.writerow(item)
