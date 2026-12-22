"""Copy the catalog to the configured PostgreSQL database without overwriting CRM data."""
from pathlib import Path
import sqlite3
import psycopg
from storage import URL

def migrate():
    if not URL or not Path('atlas.db').is_file():
        raise SystemExit('Нужны DATABASE_URL и локальный файл atlas.db')
    source = sqlite3.connect('file:atlas.db?mode=ro', uri=True)
    with psycopg.connect(URL, prepare_threshold=None) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS leads(
            id text primary key,name text,niche text,city text,region text,approx int,
            address text,phone text,email text,site text,social text,lat double precision,
            lon double precision,kind text,searchable text)""")
        db.execute("CREATE INDEX IF NOT EXISTS ix ON leads(niche,city)")
        db.execute("CREATE INDEX IF NOT EXISTS ix_city ON leads(city)")
        db.execute("CREATE TABLE IF NOT EXISTS notes(id text primary key,status text,ya text,gis text,note text)")
        db.execute("CREATE TABLE IF NOT EXISTS tests(site text primary key,stamp text,result text)")
        db.execute("CREATE TABLE IF NOT EXISTS info(source text primary key,stamp text)")
        for table in ('leads','tests','info'):
            db.execute(f'CREATE TEMP TABLE incoming_{table} (LIKE {table}) ON COMMIT DROP')
            with db.cursor().copy(f'COPY incoming_{table} FROM STDIN') as copy:
                for row in source.execute('SELECT * FROM '+table):
                    if table=='leads':
                        row += (' '.join(row[i] for i in (1,3,7,6)).casefold(),)
                    copy.write_row(row)
            cols=[x.name for x in db.execute(f'SELECT * FROM {table} LIMIT 0').description]
            updates=','.join(f'{x}=excluded.{x}' for x in cols[1:])
            conflict='nothing' if table=='tests' else 'update set '+updates
            db.execute(f'INSERT INTO {table} SELECT * FROM incoming_{table} ON CONFLICT ({cols[0]}) DO {conflict}')
        print('Всего записей:',db.execute('SELECT count(*) FROM leads').fetchone()[0])
    source.close()

if __name__=='__main__':
    migrate()
