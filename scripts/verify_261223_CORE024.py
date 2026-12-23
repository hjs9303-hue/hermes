import os, sqlite3
c = sqlite3.connect('/home/fred9303/.hermes/data/kg.db', timeout=15)
n = c.execute('select count(*) from sqlite_master').fetchone()[0]
print(n)
assert n > 0
print('OK')
