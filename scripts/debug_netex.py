import sys,gzip,urllib.request,re,collections
sys.path.insert(0,'scripts'); import netex2gpx as n
best=n.lijst_bestanden()
out=open('data/debug.txt','w')
for c in ('GD','FY'):
    raw=gzip.decompress(urllib.request.urlopen(n.BASIS+best[c]['bestand'],timeout=300).read()).decode('utf-8','replace')
    out.write(f"===== {c} {best[c]['bestand']} {len(raw)} tekens\n")
    tags=collections.Counter(re.findall(r'<([A-Za-z]+)[ >]',raw))
    out.write(' '.join(f'{k}:{v}' for k,v in tags.most_common(120))+'\n')
    for tag in ['DefaultLocationSystem','Line','ScheduledStopPoint','RoutePoint','RouteLink','Route','ServiceJourneyPattern','ServiceLink','PassengerStopAssignment','StopArea','TimingLink']:
        m=re.search(rf'<{tag}[ >].*?</{tag}>',raw,re.S)
        out.write(f'--- {tag}\n'+(m.group(0)[:1800] if m else 'GEEN')+'\n')
out.close()
