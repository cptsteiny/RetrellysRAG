import sys, json, urllib.request, re
for pkg in sys.argv[1:]:
    try:
        d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/json", timeout=30))
    except Exception as e:
        print(pkg, "ERR", e); continue
    i = d["info"]; urls = d["urls"]
    lic = i.get("license_expression") or (i.get("license") or "")[:60].replace("\n"," ")
    cls = [c.split("::")[-1].strip() for c in i["classifiers"] if c.startswith("License")]
    tags = sorted({re.sub(r'^.*?-(cp\d+|py\d+)-', r'\1-', u["filename"])[:-4] for u in urls if u["filename"].endswith(".whl")})
    ut = max((u["upload_time"] for u in urls), default="?")
    print(f"== {pkg} {i['version']} | lic={lic} {cls} | py>={i.get('requires_python')} | up={ut[:10]} | home={ (i.get('project_urls') or {}).get('Homepage') or i.get('home_page')}")
    print("   wheels:", ", ".join(tags)[:700])
