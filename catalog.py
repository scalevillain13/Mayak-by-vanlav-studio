import sqlite3,math,csv,os,sys,datetime
from collections import defaultdict
groups={
'Стоматологии':'dentist dental',
'Салоны красоты':'beauty hairdresser cosmetics nails barber',
'Автосервисы':'car_repair tyres car_wash',
'Клиники':'clinic doctors hospital physiotherapist laboratory',
'Кафе и рестораны':'cafe restaurant fast_food bar pub',
'Отели':'hotel hostel guest_house motel resort',
'Фитнес':'fitness_centre sports_centre yoga fitness_station_indoor',
'Ветеринарные клиники':'veterinary',
'Недвижимость':'estate_agent',
'Образование':'language_school driving_school music_school training tutoring',
'Мебель':'furniture kitchen interior_decoration',
'Цветы':'florist',
'Зоомагазины':'pet pet_grooming',
'Строительство и ремонт':'construction_company builder electrician plumber carpenter window_construction',
'Юридические услуги':'lawyer notary legal',
'Туризм':'travel_agency',
'Автосалоны':'car',
'Оптика':'optician',
'Кондитерские и пекарни':'bakery confectionery pastry',
'Фотостудии':'photographer photo photo_studio',
'Шиномонтаж и запчасти':'car_parts motorcycle_repair',
'Одежда и обувь':'clothes shoes',
'Аптеки':'pharmacy',
'Доставка':'courier logistics delivery_service',
'Ремонт техники':'electronics_repair mobile_phone_repair computer_repair'}
kinds={k:g for g,ks in groups.items() for k in ks.split()}
keys='amenity shop office craft leisure tourism healthcare'.split()
def connect():
 d=sqlite3.connect('atlas.db',timeout=40)
 d.row_factory=sqlite3.Row
 return d
def init():
 with connect() as d:
  d.executescript('''pragma journal_mode=WAL;
  create table if not exists leads(id text primary key,name text,niche text,city text,region text,approx int,address text,phone text,email text,site text,social text,lat real,lon real,kind text);
  create index if not exists ix on leads(niche,city);
  create table if not exists notes(id text primary key,status text,ya text,gis text,note text);
  create table if not exists tests(site text primary key,stamp text,result text);
  create table if not exists info(source text primary key,stamp text);''')
grid=defaultdict(list)
with open('city.csv') as f:
 for r in csv.DictReader(f):
  a,b=float(r['geo_lat']),float(r['geo_lon'])
  grid[int(a),int(b)].append((a,b,r['city'] or r['address'].split('г ')[-1],r['region']))
def locate(a,b,city):
 c=math.cos(math.radians(a))
 near=[(((a-x)**2+((b-y)*c)**2),n,r) for i in range(int(a)-1,int(a)+2) for j in range(int(b)-2,int(b)+3) for x,y,n,r in grid[i,j]]
 dist,n,r=min(near,default=(99,'',''))
 if city:return city,r if dist<.6 else '',0
 return (n,r,1) if dist<.035 else ('','',1)
def parse(path):
 import osmium as o
 init()
 fp=o.FileProcessor(path,o.osm.NODE|o.osm.WAY).with_filter(o.filter.KeyFilter(*keys))
 pending=defaultdict(list)
 batch=[]
 def emit(row,a,b):
  city=row.pop()
  batch.append((*row[:3],*locate(a,b,city),*row[3:-1],a,b,row[-1]))
  if len(batch)>=5000:flush()
 def flush():
  with connect() as d:d.executemany('insert or replace into leads values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',batch)
  batch.clear()
 for obj in fp:
  t=obj.tags
  kind=next((v for k in keys if (v:=t.get(k)) in kinds),None)
  if not kind:continue
  t=dict(t)
  def get(s):return (t.get('contact:'+s) or t.get(s) or '').strip()
  name=get('name:ru') or get('name') or get('brand')
  if not name:continue
  site=get('website') or get('url')
  social=get('vk') or get('instagram')
  if site.lower().startswith(('https://t.me/','http://t.me/','t.me/')):site=''
  if any(k in site.lower().split('/')[2:3] for k in ['vk.com','www.instagram.com','ok.ru','vk.ru']):social,site=site,''
  row=[obj.type_str()+str(obj.id),name,groups_inv(kind), ' '.join(filter(None,[get('addr:street'),get('addr:housenumber')])) or get('addr:full'),get('phone') or get('mobile'),get('email'),site,social,kind,get('addr:city')]
  if obj.is_node():emit(row,obj.location.lat,obj.location.lon)
  elif len(obj.nodes):pending[obj.nodes[0].ref].append(row)
 flush()
 print('ways',len(pending),flush=True)
 if pending:
  for obj in o.FileProcessor(path,o.osm.NODE).with_filter(o.filter.IdFilter(list(pending))):
   for row in pending[obj.id]:emit(row,obj.location.lat,obj.location.lon)
 flush()
 with connect() as d:
  if 'Russia' in path:d.execute('delete from info')
  d.execute('insert or replace into info values(?,?)',(os.path.basename(path),datetime.date.today().isoformat()))
  print(d.execute('select count(*) from leads').fetchone()[0])
groups_inv=kinds.get
if __name__=='__main__':parse(sys.argv[1])
