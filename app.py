from flask import Flask,request,abort,send_from_directory,Response
import json,io,csv,threading,concurrent.futures as cf
import os,hmac
from catalog import init,groups
from storage import connect,execute,CLOUD,URL
from audit import audit
app=Flask(__name__,static_folder='public/static',static_url_path='/static')
app.config.update(TRUSTED_HOSTS=None if CLOUD else ['127.0.0.1','localhost'],MAX_CONTENT_LENGTH=12000)
if not CLOUD:init()
pool=cf.ThreadPoolExecutor(4)
lock=threading.Lock()
jobs=set()
@app.before_request
def guard():
 if CLOUD:
  password=os.getenv('MAYAK_PASSWORD','')
  if not URL or not password:
   return 'Настройте DATABASE_URL и MAYAK_PASSWORD в Vercel. См. README.',503
  auth=request.authorization
  if not auth or auth.type!='basic' or auth.username!='vanlav' or not hmac.compare_digest((auth.password or '').encode(),password.encode()):
   return Response('Требуется вход',401,{'WWW-Authenticate':'Basic realm="Mayak", charset="UTF-8"'})
 if request.method=='POST'  and request.headers.get('X-Mayak')!='1':abort(403)
@app.after_request
def no_cache(response):
 response.headers['Cache-Control']='private, no-store'
 return response
@app.get('/')
def home():return send_from_directory('templates','index.html')
@app.get('/meta')
def meta():
 with connect() as db:
  return dict(groups=list(groups),cities=[r["city"] for r in db.execute("select distinct city from leads where city!='' order by city")],total=db.execute("select count(*) as total from leads").fetchone()["total"],cloud=CLOUD,sources=[dict(r) for r in db.execute('select * from info')])
statuses=['Новый','Сохранён','В работе','Клиент','Архив']
maps=['Не проверено','Есть карточка','Не найдено']
@app.post('/save')
def save():
 j=request.json
 if j['status'] not in statuses or j['ya'] not in maps or j['gis'] not in maps:abort(400)
 with connect() as db:
  execute(db,'insert into notes values(?,?,?,?,?) on conflict(id) do update set status=excluded.status,ya=excluded.ya,gis=excluded.gis,note=excluded.note',tuple(j[k] for k in ['id','status','ya','gis','note']))
 return {}
def finish(site):
 try:audit(site)
 finally:
  with lock:jobs.discard(site)
@app.post('/audit')
def run():
 ids=request.json['ids'][:20]
 if not ids:return dict(active=0)
 with connect() as db:
  sites=[r['site'] for r in execute(db,"select distinct site from leads where site!='' and id in ("+','.join('?'*len(ids))+')',ids)]
 if CLOUD:
  list(pool.map(audit,sites))
  return dict(active=0)
 for site in sites:
  with lock:
   if site not in jobs and len(jobs)<80:
    jobs.add(site);pool.submit(finish,site)
 return dict(active=len(jobs))
@app.get('/search')
@app.get('/export')
def search():
 q=request.args
 where=['1=1']
 args=[]
 for k in ['niche','city','status']:
  if q.get(k):where.append(k+'=?');args.append(q[k])
 if q.get('text'):
  where.append("strpos(searchable,?)>0" if CLOUD else "instr(fold(name||' '||city||' '||phone||' '||address),?)>0");args.append(q['text'].casefold())
 if q.get('contact'):where.append("phone!='' or email!='' or social!=''")
 mode=q.get('filter')
 filters={'none':"site=''","bad":"bad>0","crm":"crm","ai":"ai","auto":"autom","maps":"ya='Не найдено' or gis='Не найдено'","fresh":"site!='' and result is null","error":"json_extract(result,'$.error') is not null"}
 if CLOUD:filters['error']="result::jsonb->>'error' is not null"
 if mode in filters:where.append(filters[mode])
 if not q.get('status'):where.append("status!='Архив'")
 sql="""with base as (select l.*,coalesce(n.status,'Новый') status,coalesce(n.ya,'Не проверено') ya,coalesce(n.gis,'Не проверено') gis,coalesce(note,'') note,t.result,t.stamp,
 coalesce(json_array_length(result,'$.flags'),0) bad,
 (json_extract(result,'$.form')=1 or json_extract(result,'$.book')=1) crm,
 json_extract(result,'$.faq')=1 ai,
 (json_extract(result,'$.cart')=1 or json_extract(result,'$.book')=1) autom
 from leads l left join notes n using(id) left join tests t using(site))
 select * from base where ("""+') and ('.join(where)+')'
 if CLOUD:
  sql=sql[:sql.index('coalesce(json_array_length')]+"""
   coalesce(jsonb_array_length(result::jsonb->'flags'),0) bad,
   (result::jsonb->>'form'='true' or result::jsonb->>'book'='true') crm,
   (result::jsonb->>'faq'='true') ai,
   (result::jsonb->>'cart'='true' or result::jsonb->>'book'='true') autom
   """+sql[sql.index('from leads l'):]
 sql+=" order by (phone!='' or email!='') desc, (bad>0) desc, (site='') desc, (email!='') desc, (address!='') desc, name,id"
 with connect() as db:
  if request.path=='/export':
   def stream():
    with connect() as d:
     out=io.StringIO()
     w=csv.writer(out,delimiter=';',quoting=csv.QUOTE_ALL)
     yield '\ufeff'
     w.writerow('Название;Ниша;Город;Регион;Примерно;Адрес;Телефон;Почта;Сайт;Соцсеть;Статус;Яндекс;2ГИС;Заметка;Проверка;Признаки;CRM;ИИ;Автоматизация;Источник'.split(';'))
     for row in execute(d,sql,args):
      v=[row[k] for k in 'name niche city region approx address phone email site social status ya gis note stamp result crm ai autom'.split()]
      v.append('https://www.openstreetmap.org/'+('node' if row['id'][0]=='n' else 'way')+'/'+row['id'][1:])
      w.writerow(["'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x for x in v])
      yield out.getvalue();out.seek(0);out.truncate()
     yield out.getvalue()
   return Response(stream(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=mayak.csv'})
  count=execute(db,'select count(*) as total from ('+sql.split(' order by')[0]+') as matches',args).fetchone()['total']
  page=min(max(1,int(q.get('page',1))),max(1,(count+19)//20))
  rows=[dict(r) for r in execute(db,sql+' limit 20 offset ?',args+[(page-1)*20])]
  for r in rows:
   r.pop("searchable",None)
   r.update(result=json.loads(r['result'] or '{}'),busy=r['site'] in jobs)
  return dict(rows=rows,count=count,page=page,jobs=len(jobs),counts={r['status']:r['n'] for r in db.execute('select status,count(*) n from notes group by status')})
if __name__=='__main__':app.run('127.0.0.1',port=5178)
