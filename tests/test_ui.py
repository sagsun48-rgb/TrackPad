import json, base64, glob, sys
from playwright.sync_api import sync_playwright
g = json.load(open('/home/claude/TrackPad3/greetings.json', encoding='utf-8'))
cov = {f"id{n}": "data:image/png;base64," + base64.b64encode(open(f, 'rb').read()).decode() for n, f in enumerate(sorted(glob.glob('/tmp/covers/*.png')))}
recent = [{"id": "id0", "title": "Neon Skyline", "artist": "Lumen Drive", "dur": 214, "cover": True},
          {"id": "id1", "title": "Глубина", "artist": "Северный ветер", "dur": 187, "cover": True},
          {"id": "id2", "title": "Paper Planes (Extended Version With A Very Long Title)", "artist": "Avenue 9", "dur": 236, "cover": True},
          {"id": "id3", "title": "Midnight Static", "artist": "Kairo", "dur": 199, "cover": True},
          {"id": "id4", "title": "Ocean Eyes in Space", "artist": "Nova & The Tides", "dur": 251, "cover": True},
          {"id": "id9", "title": "No Cover Song", "artist": "Somebody", "dur": 0, "cover": False}]
mock = '''
window.calls=[];window.C=%s;window.R=%s;window.COV=%s;window.OV=false;window.FAILED=[];window.HERR="";window.MERR="";
const D=JSON.stringify(C);
const st=(full)=>{const cfg={...C};if(!full)delete cfg.avatar;return {cfg,track:{id:"id0",title:R.length?"Neon Skyline":"",artist:"Lumen Drive",playing:true,pos:72,dur:214},cover:R.length>0,recent:R,failed:FAILED,stats:{day:"x",today:5,total:12,seconds:8000},overlay:OV,helper:!HERR,helper_error:HERR,media_error:MERR,version:"3.0",greetings:%s}};
window.pywebview={api:{get_state:async f=>{calls.push("get_state");return st(!!f)},get_cover:async id=>COV[id]||"",save:async c=>{calls.push(["save",c]);Object.assign(C,c);return st(true)},reset:async()=>{calls.push("reset");C.name="";C.avatar="";R=[];return st(true)},
control:async a=>calls.push(["control",a]),overlay:async v=>{calls.push(["overlay",v]);OV=v===null?!OV:v;return true},window:async a=>calls.push(["window",a]),pause_hotkeys:async p=>calls.push(["pause",p])}};
addEventListener("load",()=>dispatchEvent(new Event("pywebviewready")));
'''
C = {"name": "", "avatar": "", "color": "#b4ff5a", "lang": "ru", "accent": "#b4ff5a", "glass": 20, "alpha": 6, "radius": 20, "size": 100, "theme": "glass", "view": "bar", "on_top": True, "autostart": False, "tray": True, "hello": True, "keys": {"prev": "F6", "play": "F7", "next": "F8", "hide": "F9", "show": "F10"}, "overlay_pos": {}, "overlay_visible": False}
out = sys.argv[1] if len(sys.argv) > 1 else '/tmp/ui'
import os; os.makedirs(out, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1280, 'height': 800})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
    pg.add_init_script(mock % (json.dumps(C), json.dumps(recent), json.dumps(cov), json.dumps(g)))
    pg.goto('file:///home/claude/TrackPad3/ui.html'); pg.wait_for_timeout(400)
    pg.screenshot(path=f'{out}/0_reg.png')
    pg.fill('#name', 'Игрок'); pg.click('#start'); pg.wait_for_timeout(900)
    pg.screenshot(path=f'{out}/1_home.png')
    for n, name in enumerate(['Дизайн', 'Горячие клавиши', 'Язык', 'Настройки'], 2):
        pg.click(f'#nav >> text={name}'); pg.wait_for_timeout(350); pg.screenshot(path=f'{out}/{n}.png')
    # key capture: click the F9 chip, press Ctrl+Shift+K
    pg.click('#nav >> text=Горячие клавиши'); pg.wait_for_timeout(200)
    pg.click('button.k >> text=F9'); pg.wait_for_timeout(150); pg.screenshot(path=f'{out}/7_capture.png')
    pg.keyboard.press('Control+Shift+K'); pg.wait_for_timeout(300)
    print('keys after capture', pg.evaluate('C.keys'))
    pg.click('button.k >> text=F6'); pg.keyboard.press('F8'); pg.wait_for_timeout(300)
    print('keys after swap', pg.evaluate('C.keys'))
    pg.evaluate('FAILED=["F7"];HERR="exit 1: ModuleNotFoundError: No module named PySide6"'); pg.wait_for_timeout(900)
    pg.screenshot(path=f'{out}/8_failed.png')
    pg.evaluate('FAILED=[];HERR=""')
    pg.click('#me'); pg.wait_for_timeout(350); pg.screenshot(path=f'{out}/6_profile.png')
    for b2 in ['#w-min', '#w-max', '#w-close', '#b-next', '#pp', '#ov']:
        pg.click(b2); pg.wait_for_timeout(150)
    pg.wait_for_timeout(700); pg.screenshot(path=f'{out}/9_after.png')
    print('calls', [c for c in pg.evaluate('calls') if c != 'get_state'])
    pg.click('#nav >> text=Язык'); pg.click('text=English'); pg.wait_for_timeout(300); pg.click('#nav >> text=Home'); pg.wait_for_timeout(300)
    pg.screenshot(path=f'{out}/10_en.png')
    pg.click('#me'); pg.click('text=Log out'); pg.click('text=Click again'); pg.wait_for_timeout(500)
    print('reg visible after logout', pg.is_visible('#reg'))
    pg.fill('#name', 'Max'); pg.click('#start'); pg.wait_for_timeout(600)
    pg.screenshot(path=f'{out}/11_empty.png')
    print('errors', errs); b.close()
