import csv,json,math
from collections import defaultdict
from catalog import connect,locate
small=defaultdict(list)
with open('places.csv') as f:
 for a,b,n,k in csv.reader(f):
  a,b=float(a),float(b)
  small[int(a*10),int(b*10)].append((a,b,n,k))
zones=[]
with open('capitals.json') as f:
 for name,g in json.load(f).items():
  for poly in g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']]:
   ring=poly[0]
   xs,ys=zip(*ring)
   zones.append((min(xs),max(xs),min(ys),max(ys),list(zip(ring,ring[1:])),name))
def city(a,b):
 for x,X,y,Y,pairs,n in zones:
  if x<=b<=X and y<=a<=Y and sum(1 for (i,j),(u,v) in pairs if (j>a)!=(v>a) and b<(u-i)*(a-j)/(v-j)+i)%2:return n,n
 n,r,_=locate(a,b,'')
 c=math.cos(math.radians(a))
 near=[(((a-x)**2+((b-y)*c)**2),name,k) for i in range(int(a*10)-1,int(a*10)+2) for j in range(int(b*10)-2,int(b*10)+3) for x,y,name,k in small[i,j]]
 dist,town=min(((d,s) for d,s,k in near if k in ('city','town')),default=(99,''))
 d,s=min(((d,s) for d,s,k in near if k in ('village','hamlet','isolated_dwelling')),default=(99,''))
 if d<.00075 and dist>.002 and dist>5*d:return s,r
 if dist<.01 and (not n or dist<.001):return town,r
 return n,r
with connect() as db:
 rows=db.execute('select lat,lon,id from leads where approx=1').fetchall()
 for i in range(0,len(rows),5000):
  batch=[(*city(a,b),key) for a,b,key in rows[i:i+5000]]
  db.executemany('update leads set city=?,region=? where id=?',batch)
  db.commit()
