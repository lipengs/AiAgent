# -*- coding: utf-8 -*-
import sqlite3, shutil, os, sys
sys.stdout.reconfigure(encoding="utf-8")
src = r"e:\pythonAll\job_crawler\chrome_profile\Default\Network\Cookies"
dst = os.path.join(os.environ["TEMP"], "cookies_copy.db")
shutil.copyfile(src, dst)
con = sqlite3.connect(dst)
rows = con.execute(
    "select host_key, name, length(encrypted_value) from cookies where host_key like '%zhipin%' order by name"
).fetchall()
for r in rows:
    print(r)
print("TOTAL", len(rows))
