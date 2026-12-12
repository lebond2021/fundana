
import json,re
src=open('web/app.js',encoding='utf-8',newline='').read()
i=src.find('"<div>" + legend + ')
seg=src[i:i+220]
print(json.dumps(seg, ensure_ascii=True))
