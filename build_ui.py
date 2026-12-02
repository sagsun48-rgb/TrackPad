import re, json
def L(n):
    s=open(f'/home/claude/icons/node_modules/lucide-static/icons/{n}.svg').read()
    return re.sub(r'\s+',' ',s[s.index('<svg'):]).strip()
I={k:L(v) for k,v in [('home','house'),('design','palette'),('keys','keyboard'),('lang','languages'),('set','settings'),('pip','picture-in-picture-2'),('pencil','pencil'),('out','log-out'),('min','minus'),('max','square'),('close','x'),('warn','triangle-alert'),('check','check')]}
src=open('/home/claude/ui_src/ui.html',encoding='utf-8').read()
T=open('/home/claude/ui_src/T.js',encoding='utf-8').read()
assert src.count('/*T*/')==1 and src.count('/*I*/')==1
out=src.replace('/*T*/',T.strip()).replace('/*I*/','const I='+json.dumps(I)+';')
open('/home/claude/TrackPad3/ui.html','w',encoding='utf-8').write(out)
print('ui.html', len(out))
