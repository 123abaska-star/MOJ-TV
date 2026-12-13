import urllib.request, re, subprocess, concurrent.futures, json
from pathlib import Path
BASE="https://iptv-org.github.io/iptv/"
SOURCES=[BASE+"countries/hr.m3u",BASE+"regions/balkan.m3u"]+[BASE+"countries/"+c+".m3u" for c in ("ba","rs","si","me","mk")]+["https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_croatia.m3u8","https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8","https://broadcastatlas.com/official.m3u"]+[BASE+"categories/"+c+".m3u" for c in ("movies","series","documentary","culture","science","lifestyle","cooking","travel","sports","auto")]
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
def select(line):
    name=line.rsplit(",",1)[-1].strip()
    ident=attr(line,"tvg-id")
    group=attr(line,"group-title").lower()
    country=(attr(line,"tvg-country") or ident.split("@")[0].rsplit(".",1)[-1]).lower()
    if any(x in (group+" "+name.lower()) for x in ["adult","xxx","porn"]): return None
    if re.search(r"\b(hbo|arena\s*sport|sport\s*klub|max\s*sport|cine\s*star|sky\s*sports|be\s*in\s*sports|discovery channel|national geographic|eurosport)\b",name,re.I): return None
    if country in REG:
        if country!="hr" and re.search(r"folk|radio|estrada|jazz|rock tv|hram|zico|veseljak",name,re.I): return None
        cat=REG[country]
    elif any(x in group for x in ["croatia","croatian"]): cat=REG["hr"]
    elif any(x in group for x in ["bosnia","serbia","slovenia","montenegro","macedonia"]): cat=REG["ba"]
    else:
        cat=next((v for k,v in CATS.items() if k in name.lower()),None) or next((v for k,v in CATS.items() if k in group),None)
        if not cat and "culture" in group: cat="04 Povijest i kultura"
        if not cat or cat=="11 Vijesti": return None
        lang=attr(line,"tvg-language").lower()
        if not lang and country not in ["us","gb","ca","au","nz","ie"] and not re.search(r"pluto|fashion|travel|documentary|history|cooking|food|sport|wild|nature",name,re.I): return None
        if lang and not any(x in lang for x in ["eng","hrv","bos","srp","slv","english","croatian","serbian","bosnian"]): return None
    return cat,name,ident
def probe(item):
    cat,name,ident,line,url=item
    try:
        p=subprocess.run(["ffprobe","-v","error","-rw_timeout","8000000","-select_streams","v:0","-show_entries","stream=width,height","-of","json",url],capture_output=True,text=True,timeout=18)
        streams=json.loads(p.stdout).get("streams",[])
        if p.returncode==0 and streams and streams[0].get("width",0)>0:
            q=subprocess.run(["ffmpeg","-nostdin","-v","error","-rw_timeout","8000000","-i",url,"-map","0:v:0","-t","8","-f","null","-"],capture_output=True,timeout=25)
            if q.returncode==0: return item,streams[0].get("height",0)
    except Exception: pass
    return None
def channel_key(item):
    name=item[1]
    hrt=re.match(r"^HRT\s*([1-4])\b",name,re.I)
    if hrt: return "hrt"+hrt.group(1)+".hr"
    return item[2].split("@")[0].lower() or re.sub(r"\s*\((?:\d+p|HD|SD)\)$","",name,flags=re.I).lower()
def main():
    items=[]; seen=set()
    for source in SOURCES:
        try:
            for line,url in entries(get(source)):
                country_match=re.search(r"/countries/([a-z]{2})\.m3u$",source)
                forced="hr" if "playlist_croatia" in source else (country_match.group(1) if country_match else "")
                if forced and not attr(line,"tvg-country"):
                    line=re.sub(r"^(#EXTINF:[^ ]+)",lambda m:m.group(1)+' tvg-country="'+forced.upper()+'"',line,count=1)
                category_match=re.search(r"/categories/([a-z]+)\.m3u$",source)
                if category_match and not attr(line,"group-title"):
                    line=re.sub(r"^(#EXTINF:[^ ]+)",lambda m:m.group(1)+' group-title="'+category_match.group(1)+'"',line,count=1)
                s=select(line)
                if s and url not in seen:
                    seen.add(url); items.append((*s,line,url))
        except Exception as e: print(source,e)
    items.sort(key=lambda i:(i[0],not bool(re.match(r"^(HRT\s*[1-4]|RTL|Nova TV|Doma TV|CMC)\b",i[1],re.I)),i[1].lower()))
    print("Selected",len(items),"candidates from",len(SOURCES),"sources",flush=True)
    best={}
    report=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for candidate,result in zip(items,pool.map(probe,items)):
            report.append({"channel":candidate[1],"group":candidate[0],"status":"decoded" if result else "failed_or_geo_restricted"})
            if not result: continue
            item,h=result
            key=channel_key(item)
            if key not in best or h>best[key][1]: best[key]=(item,h)
    Path("test-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    # Keep geographically marked Croatian public channels as unverified candidates.
    for item in items:
        cat,name,ident,line,url=item
        if cat=="01 Hrvatska" and re.match(r"^HRT\s*[1-4]\b",name,re.I) and ("Ⓖ" in name or "geo" in name.lower()):
            key=item[2].split("@")[0].lower() or item[1].lower()
            if key not in best:
                best[key]=(("00 HRT - lokalno neprovjereno",name,ident,line,url),0)
    if not best: raise SystemExit("No working channels; keeping previous playlist")
    out=["#EXTM3U"]
    for (cat,name,ident,line,url),h in sorted(best.values(),key=lambda x:(x[0][0],x[0][1].lower())):
        if 'group-title="' in line: line=re.sub(r'group-title="[^"]*"','group-title="'+cat+'"',line)
        else:
            head,sep,tail=line.partition(","); line=head+' group-title="'+cat+'"'+sep+tail
        out.extend([line,url])
    Path("playlist.m3u").write_text("\n".join(out)+"\n",encoding="utf-8")
    print("Published:",len(best),"of",len(items),"including explicitly marked unverified HRT candidates")
if __name__=="__main__": main()
