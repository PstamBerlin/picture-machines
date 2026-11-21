# The bugs found on 21 Nov 2026 stay fixed. Every check here failed before the fix.
#   python3 tests/bugs_test.py
# Needs the local server: python3 -m http.server 8791 --bind 127.0.0.1 --directory ~/picture-machines
import asyncio, base64, io, os, sys
from playwright.async_api import async_playwright
from PIL import Image, ImageChops, ImageFilter, ImageStat
ROOT = os.path.expanduser('~/picture-machines'); URL = 'http://127.0.0.1:8791/docs/index.html'; HARNESS = 'http://127.0.0.1:8791/tests/harness.html'
fails = []
def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (' ' + str(detail) if detail != '' else ''))
    if not ok: fails.append(name)
DONE = "!document.getElementById('result').hidden && document.getElementById('busy').hidden && window.pm.state.last && window.pm.state.last.id === window.pm.state.id"
# a test picture made in the page (never a real photo): flat colours with the speckle a camera and a JPG leave behind
NOISY = """(async () => { const c = document.createElement('canvas'); c.width = 1200; c.height = 900; const g = c.getContext('2d');
  g.fillStyle = '#19a0e0'; g.fillRect(0, 0, 1200, 900); g.fillStyle = '#f2ead0'; g.fillRect(700, 150, 350, 600);
  const d = g.getImageData(0, 0, 1200, 900); let s = 7; const r = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; };
  for (let i = 0; i < d.data.length; i += 4) { const n = (r() + r() + r() - 1.5) * 16; d.data[i] += n; d.data[i + 1] += n; d.data[i + 2] += n; }
  g.putImageData(d, 0, 0); return c.toDataURL('image/jpeg', 0.8); })()"""
STRIP = """(async (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
  g.fillStyle = '#c2302b'; if (w > h) for (let x = 0; x < w; x += 130) g.fillRect(x, 0, 60, h); else for (let y = 0; y < h; y += 130) g.fillRect(0, y, w, 60);
  return new Promise((ok) => c.toBlob(ok, 'image/png')); })"""
async def shot(p):
    png = await p.evaluate("document.getElementById('c').toDataURL('image/png')")
    return Image.open(io.BytesIO(base64.b64decode(png.split(',')[1]))).convert('RGB')
async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.launch(channel='chrome', headless=True)
        # ---------- the machines themselves ----------
        p = await b.new_page(); await p.goto(HARNESS); await p.wait_for_function('window.run && window.MACHINES')
        noisy = await p.evaluate(NOISY)
        for style in ('clean', 'retro'):
            await p.evaluate('([u, st]) => run("comic", u, 1200, { style: st, frame: false })', [noisy, style]); im = await shot(p)
            box = im.crop((60, 60, 640, 840)).convert('L'); dark = sum(1 for v in box.getdata() if v < 70) / (box.width * box.height) * 100
            check(f'Comic {style}: a flat colour with photo speckle stays clean in the big saved picture (no dirty ink dots)', dark < (0.05 if style == 'clean' else 0.3), f'{dark:.2f}% dark pixels')
        for pic in ('/tests/img/scene.jpg', '/docs/sample.jpg'):
            ims = []
            for size in (600, 1600):
                await p.evaluate('([u, s]) => run("comic", u, s)', [pic, size]); ims.append(await shot(p))
            a = ims[0].filter(ImageFilter.GaussianBlur(4)); bb = ims[1].resize(ims[0].size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(4))
            diff = sum(ImageStat.Stat(ImageChops.difference(a, bb)).mean) / 3
            check(f'Comic: the small preview and the saved picture look alike ({pic.split("/")[-1]})', diff < 3.0, f'{diff:.1f} of 255 apart')
        r6 = await p.evaluate('run("comic", "/tests/img/scene.jpg", 600)'); ink = int(r6['stats'][0].split(' ')[0].replace(',', ''))
        check('Comic: the preview really draws ink lines (they were missing at preview size)', ink > 3000, r6['stats'][0])
        await p.close()
        # ---------- the page ----------
        ctx = await b.new_context(viewport={'width': 1360, 'height': 860}, accept_downloads=True); p = await ctx.new_page(); errs = []
        p.on('pageerror', lambda e: errs.append(str(e))); p.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        await p.goto(URL); await p.wait_for_timeout(400)
        # a very wide and a very tall strip
        for w, h, name in ((4000, 30, 'wide'), (30, 4000, 'tall')):
            await p.evaluate("async ([w, h]) => window.pm.setPhoto(await (" + STRIP + ")(w, h))", [w, h]); await p.wait_for_timeout(500)
            msg = await p.evaluate("document.getElementById('toast').textContent")
            ok = True; sizes = {}
            for mid in ('tag', 'pixel', 'bricks', 'litho', 'stamp'):
                await p.click(f'.card[data-id="{mid}"]')
                try: await p.wait_for_timeout(200); await p.wait_for_function(DONE, timeout=30000)
                except Exception: ok = False; sizes[mid] = 'never finished'; continue
                s = await p.evaluate("[window.pm.state.last.w, window.pm.state.last.h, !!window.pm.state.last.stl]"); sizes[mid] = s
                if max(s[0], s[1]) > 3000 or (mid in ('tag', 'litho', 'stamp') and not s[2]): ok = False
            view = await p.evaluate("(() => { const r = document.getElementById('view').getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })()")
            check(f'a very {name} strip is cut to its middle part, says so, and every machine copes', ok and 'middle part' in msg and min(view) >= 40, [msg, sizes, view])
        # quick clicking right after a photo goes in: every card still gets its little picture
        await p.evaluate("async () => window.pm.setPhoto(await (await fetch('../tests/img/scene.jpg')).blob())"); await p.wait_for_timeout(50)
        for mid in ('comic', 'glass', 'poster', 'sketch'): await p.click(f'.card[data-id="{mid}"]'); await p.wait_for_timeout(40)
        await p.wait_for_function(DONE, timeout=40000)
        try: await p.wait_for_function("[...document.querySelectorAll('.card')].every((c) => c.querySelector('canvas') && c.dataset.of === String([...document.querySelectorAll('.card')].map((x) => +x.dataset.of || 0).reduce((a, b) => Math.max(a, b), 0)))", timeout=30000); good = True
        except Exception: good = False
        check('choosing machines quickly: all eleven cards show this photo', good, await p.evaluate("[...document.querySelectorAll('.card')].filter((c) => !c.querySelector('canvas')).map((c) => c.dataset.id)"))
        # Save while the preview is still being made: the bar says so, and the file comes
        await p.click('.card[data-id="paint"]'); await p.wait_for_function(DONE, timeout=40000)
        nudge = "(v) => { const i = document.querySelector('[data-c=detail] input'); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); }"
        await p.evaluate(nudge, 80); await p.wait_for_timeout(140); seen = []
        async with p.expect_download(timeout=60000) as dl:
            await p.click('#saveBtn')
            for _ in range(4): await p.wait_for_timeout(50); seen.append(await p.evaluate("!document.getElementById('busy').hidden && document.getElementById('busyText').textContent"))
        check('Save pressed while the preview is still working: the bar shows "Making it full size"', 'Making it full size' in seen, seen)
        await p.wait_for_function(DONE, timeout=40000)
        got = None
        try:
            async with p.expect_download(timeout=30000) as dl2:
                await p.click('#saveBtn'); await p.wait_for_timeout(120); await p.evaluate(nudge, 30)
            got = (await dl2.value).suggested_filename
        except Exception: pass
        await p.wait_for_function(DONE, timeout=40000)
        check('a slider moved while saving: the picture is still saved, then the new setting is shown', got == 'picture-machines-paint.png' and await p.evaluate("document.querySelector('[data-c=detail] input').value") == '30', got)
        # right after choosing a print machine nothing from the machine before can be saved
        await p.click('.card[data-id="comic"]'); await p.wait_for_function(DONE, timeout=40000)
        await p.click('.card[data-id="litho"]'); dis = await p.evaluate("document.getElementById('saveBtn').disabled"); name = None
        try:
            async with p.expect_download(timeout=1500) as dl3: await p.click('#save2Btn', timeout=1000)
            name = (await dl3.value).suggested_filename
        except Exception: pass
        check('just after choosing a 3D machine: no file from the machine before it', dis and (name is None or 'lithophane' in name), [dis, name])
        await p.wait_for_function(DONE, timeout=40000)
        # settings remembered from an older version that no longer fit
        await p.evaluate("localStorage.setItem('picture-machines-v1', JSON.stringify({ id: 'pixel', opts: { pixel: { size: 99999, palette: 'gone', dither: 7, grid: 'yes' }, comic: 'broken' } }))")
        await p.reload(); await p.wait_for_timeout(500); await p.click('#sampleBtn')
        try: await p.wait_for_function(DONE, timeout=25000); r = await p.evaluate("[window.pm.state.last.w, window.pm.state.last.h]")
        except Exception: r = None
        await p.click('.card[data-id="comic"]')
        try: await p.wait_for_timeout(200); await p.wait_for_function(DONE, timeout=25000); r2 = True
        except Exception: r2 = False
        check('remembered settings that no longer fit are put right instead of breaking the machine', bool(r) and max(r) < 2000 and r2, [r, r2])
        check('no page errors', not errs, errs[:3])
        await b.close()
    # ---------- the link picture ----------
    og = os.path.join(ROOT, 'docs', 'og.png'); html = open(os.path.join(ROOT, 'docs', 'index.html')).read()
    check('the picture shown when the link is shared exists and the page names it with its full address', os.path.exists(og) and Image.open(og).size == (1200, 630) and 'content="https://pictures.peterstam.eu/og.png"' in html)
    print('\n%d failures' % len(fails)); sys.exit(1 if fails else 0)
asyncio.run(main())
