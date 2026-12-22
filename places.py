import osmium as o, csv
with open('places.csv','w') as f:
 w=csv.writer(f)
 for n in o.FileProcessor('Russia.pbf',o.osm.NODE).with_filter(o.filter.KeyFilter('place')):
  if n.tags.get('place') in ('town','city','village','hamlet','isolated_dwelling'):
   name=n.tags.get('name:ru') or n.tags.get('name')
   if name:w.writerow([n.location.lat,n.location.lon,name,n.tags['place']])
