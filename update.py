import urllib.request, re, subprocess, concurrent.futures, json
from pathlib import Path
BASE="https://iptv-org.github.io/iptv/"
REGIONAL_COUNTRIES=("hr","ba","rs","si","me","mk")
LANGS=("eng","hrv","bos","srp","slv","mkd")
LANG_SOURCES=[BASE+"languages/"+c+".m3u" for c in LANGS]
CATEGORY_NAMES={
    "movies":"03 Filmovi","series":"04 Serije","classic":"03 Filmovi","comedy":"04 Serije",
    "documentary":"06 Dokumentarci","culture":"05 Povijest i kultura","science":"06 Dokumentarci",
    "education":"06 Dokumentarci","lifestyle":"07 Moda i lifestyle","cooking":"08 Kuhanje",
    "travel":"09 Putovanja","outdoor":"09 Putovanja","sports":"10 Sport","auto":"11 Auto i tehnologija",
    "entertainment":"12 Zabava","kids":"13 Djecji","animation":"13 Djecji","music":"14 Glazba",
    "news":"15 Vijesti","business":"15 Vijesti","general":"16 Ostali opci","public":"16 Ostali opci","family":"12 Zabava"
}
SOURCES=[BASE+"countries/"+c+".m3u" for c in REGIONAL_COUNTRIES]+[BASE+"regions/balkan.m3u","https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_croatia.m3u8","https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8","https://broadcastatlas.com/official.m3u"]+[BASE+"categories/"+c+".m3u" for c in CATEGORY_NAMES]+LANG_SOURCES
LANG_CACHE={}
ENGLISH_IDS=set()
REGIONAL_IDS=set()
TARGETS=("HRT 1","HRT 2","HRT 3","HRT 4","HRT International","RTL","RTL 2","Nova TV","Doma TV","RTL Kockica","RTL Living","RTL Crime","RTL Passion","CMC","Sportska Televizija","TV Dalmacija","TV Jadran","Kanal Ri","Z1","OTV","TV Zapad","Libertas TV","Diadora TV","SBTV","Osjecka televizija","Plava Vinkovacka","VTV","TV Sabor","N1","Hayat","BHT 1","FTV","RTV HB","RTRS","RTV BN","RTS 1","RTS 2","RTCG","SLO 1","SLO 2","Al Jazeera Balkans","Bloomberg Adria","Euronews","DW","France 24","Sky News","CNBC","CNN","CGTN Documentary","Fashion TV","Travelxp","Travel Channel","Food Network","Kitchen TV","24Kitchen","Doku TV","Docubox","BBC Earth","History","Viasat History","Discovery","National Geographic","HBO","CineStar","Arena Sport","Sport Klub","MaxSport","Eurosport","FilmBox","AMC","HGTV","Motorvision TV")
def normalized(value):
    return re.sub(r"[^a-z0-9]","",value.casefold())
def target_rank(name):
    n=normalized(name)
    return 0 if any(n==normalized(t) or n.startswith(normalized(t)+"hd") or n.startswith(normalized(t)+"1080") for t in TARGETS) else 1
def channel_id(line):
    return attr(line,"tvg-id").split("@")[0].lower()

REG={"hr":"01 Hrvatska","ba":"02 Regija","rs":"02 Regija","si":"02 Regija","me":"02 Regija","mk":"02 Regija"}
CATS={"movie":"03 Filmovi","series":"03 Filmovi","history":"04 Povijest","documentary":"05 Dokumentarci","fashion":"06 Moda","lifestyle":"06 Moda","cooking":"07 Kuhanje","food":"07 Kuhanje","travel":"08 Putovanja","sport":"09 Sport","auto":"10 Ostalo","science":"10 Ostalo","nature":"05 Dokumentarci","news":"11 Vijesti"}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"MOJ-TV/1.0"}),timeout=30) as r:
        return r.read(20000000).decode("utf-8-sig","replace")
def attr(line,key):
    m=re.search(r'\b'+key+r'="([^"]*)"',line)
    return m.group(1) if m else ""
def entries(data):
    line=""
    for s in data.splitlines():
        s=s.strip()
        if s.startswith("#EXTINF:"): line=s
        elif s.startswith(("http://","https://")) and line:
            yield line,s
            line=""
def select(line, source):
    name=line.rsplit(",",1)[-1].strip()
    ident=attr(line,"tvg-id")
    group=attr(line,"group-title").lower()
    country=(attr(line,"tvg-country") or ident.split("@")[0].rsplit(".",1)[-1]).lower()
    lang=attr(line,"tvg-language").lower()
    cid=channel_id(line)
    if any(x in (group+" "+name.lower()) for x in ["adult","xxx","porn"]): return None
    if re.search(r"\b(hbo|arena\s*sport|sport\s*klub|max\s*sport|cine\s*star|sky\s*sports|be\s*in\s*sports|discovery channel|national geographic|nat geo|eurosport|viasat history|viasat nature|viasat explore|polsat|eleven sports|film\s*box|pickbox|24kitchen|bbc earth|cnn international)\b",name,re.I): return None
    if re.match(r"^history(?:\s*2)?(?:\s*\(|\s*$)",name,re.I): return None
    if re.search(r"\b(?:RT Documentary|Russia Today|RT Español|RT Arabic)\b",name,re.I): return None
    if country in REG:
        cat=REG[country]
    elif cid and cid in REGIONAL_IDS:
        cat="02 Regija"
    else:
        language_ok=(bool(cid and cid in ENGLISH_IDS) or bool(re.search(r"\b(?:eng|english)\b",lang)) or (not lang and country in ("us","gb","ca","au","nz","ie")))
        if not language_ok and not source.endswith("/languages/eng.m3u"): return None
        if lang and not re.search(r"\b(?:eng|english)\b",lang) and cid not in ENGLISH_IDS: return None
        category_match=re.search(r"/categories/([a-z]+)\.m3u$",source)
        if re.search(r"history|historical|archaeolog",name,re.I): cat="05 Povijest i kultura"
        elif re.search(r"fashion|style|lifestyle",name,re.I): cat="07 Moda i lifestyle"
        elif re.search(r"cook|food|kitchen",name,re.I): cat="08 Kuhanje"
        elif re.search(r"travel|tourism",name,re.I): cat="09 Putovanja"
        elif re.search(r"documentary|documentaries|nature|wildlife",name,re.I): cat="06 Dokumentarci"
        else:
            cat=next((v for k,v in CATEGORY_NAMES.items() if k in [x.strip() for x in re.split(r"[;|,]",group)]),None)
            if not cat and category_match: cat=CATEGORY_NAMES.get(category_match.group(1))
            if not cat:
                cat=next((v for k,v in {"movie":"03 Filmovi","cinema":"03 Filmovi","series":"04 Serije","sport":"10 Sport","news":"15 Vijesti","music":"14 Glazba"}.items() if k in name.lower()),"16 Ostali opci")
        if cat=="16 Ostali opci" and target_rank(name) and not re.search(r"pluto|plex|roku|bbc|pbs|cbs|nbc|abc|channel 4|itv|sky news",name,re.I): return None
    return cat,name,ident
def probe(item):
    cat,name,ident,line,url=item
    try:
        p=subprocess.run(["ffprobe","-v","error","-rw_timeout","8000000","-select_streams","v:0","-show_entries","stream=width,height","-of","json",url],capture_output=True,text=True,timeout=18)
        streams=json.loads(p.stdout).get("streams",[])
        if p.returncode==0 and streams and streams[0].get("width",0)>0:
            q=subprocess.run(["ffmpeg","-nostdin","-hide_banner","-v","error","-xerror","-rw_timeout","8000000","-i",url,"-map","0:v:0","-map","0:a:0?","-t","10","-progress","pipe:1","-nostats","-f","null","-"],capture_output=True,text=True,timeout=35)
            frames=[int(v) for v in re.findall(r"(?m)^frame=(\d+)\s*$",q.stdout)]
            times=[int(v) for v in re.findall(r"(?m)^out_time_us=(\d+)\s*$",q.stdout)]
            if q.returncode==0 and max(frames,default=0)>=20 and max(times,default=0)>=9000000 and "progress=end" in q.stdout:
                return item,streams[0].get("height",0)
    except Exception: pass
    return None
def channel_key(item):
    name=item[1]
    hrt=re.match(r"^HRT\s*([1-4])\b",name,re.I)
    if hrt: return "hrt"+hrt.group(1)+".hr"
    return item[2].split("@")[0].lower() or re.sub(r"\s*\((?:\d+p|HD|SD)\)$","",name,flags=re.I).lower()
def main():
    items=[]; seen=set()
    for source in LANG_SOURCES:
        try:
            LANG_CACHE[source]=get(source)
            target=ENGLISH_IDS if source.endswith("/eng.m3u") else REGIONAL_IDS
            target.update(channel_id(line) for line,url in entries(LANG_CACHE[source]) if channel_id(line))
        except Exception as e: print("Language index unavailable",source,e,flush=True)
    for source in SOURCES:
        try:
            for line,url in entries(LANG_CACHE[source] if source in LANG_CACHE else get(source)):
                country_match=re.search(r"/countries/([a-z]{2})\.m3u$",source)
                forced="hr" if "playlist_croatia" in source else (country_match.group(1) if country_match else "")
                if forced and not attr(line,"tvg-country"):
                    line=re.sub(r"^(#EXTINF:[^ ]+)",lambda m:m.group(1)+' tvg-country="'+forced.upper()+'"',line,count=1)
                category_match=re.search(r"/categories/([a-z]+)\.m3u$",source)
                if category_match and not attr(line,"group-title"):
                    line=re.sub(r"^(#EXTINF:[^ ]+)",lambda m:m.group(1)+' group-title="'+category_match.group(1)+'"',line,count=1)
                s=select(line,source)
                if s and url not in seen:
                    seen.add(url); items.append((*s,line,url))
        except Exception as e: print(source,e)
    items.sort(key=lambda i:(i[0],target_rank(i[1]),i[1].lower()))
    print("Selected",len(items),"candidates from",len(SOURCES),"sources",flush=True)
    best={}
    report=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        for candidate,result in zip(items,pool.map(probe,items)):
            report.append({"channel":candidate[1],"group":candidate[0],"status":"decoded_10s" if result else "failed_or_geo_restricted"})
            if not result: continue
            item,h=result
            key=channel_key(item)
            if key not in best or h>best[key][1]: best[key]=(item,h)
    Path("test-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    # Strict mode: never publish a candidate that did not pass this run.
    if not items: raise SystemExit("No candidates downloaded; refresh failed")
    out=["#EXTM3U"]
    for (cat,name,ident,line,url),h in sorted(best.values(),key=lambda x:(x[0][0],target_rank(x[0][1]),x[0][1].lower())):
        if 'group-title="' in line: line=re.sub(r'group-title="[^"]*"','group-title="'+cat+'"',line)
        else:
            head,sep,tail=line.partition(","); line=head+' group-title="'+cat+'"'+sep+tail
        out.extend([line,url])
    Path("playlist.m3u").write_text("\n".join(out)+"\n",encoding="utf-8")
    coverage=[]
    for target in TARGETS:
        t=normalized(target)
        def matches(n):
            n=normalized(n)
            return n==t or n.startswith(t+"hd") or n.startswith(t+"1080") or n.startswith(t+"720") or n.startswith(t+"sd")
        found=[x for x in report if matches(x["channel"])]
        published=any(matches(x[0][1]) for x in best.values())
        coverage.append({"target":target,"status":"published" if published else "failed_test" if found else "no_eligible_source","candidates":len(found)})
    Path("coverage.json").write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Published:",len(best),"of",len(items),"all passed decoding test")
if __name__=="__main__": main()
