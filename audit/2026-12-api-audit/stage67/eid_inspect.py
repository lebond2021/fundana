import json, urllib.request, urllib.parse
code="013780"
pairs = [("sEcho","1"),("iColumns","4"),("sColumns",""),("iDisplayStart","0"),("iDisplayLength","50"),
         ("mDataProp_0","fundCode"),("mDataProp_1","fundName"),("mDataProp_2","shareNetValue"),
         ("mDataProp_3","totalNetValue"),("mDataProp_4","valuationDate"),("fundType",""),
         ("fundCompanyShortName",""),("fundCode",code),("fundName",""),("startDate","2026-12-01"),("endDate","2026-12-09")]
ao = json.dumps([{"name":k,"value":v} for k,v in pairs], ensure_ascii=False)
url = "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData=" + urllib.parse.quote(ao)
req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8","ignore"))
print(json.dumps({"keys": list(data.keys()), "total": data.get("iTotalRecords"), "first": (data.get("aaData") or [])[:4]}, ensure_ascii=False))
