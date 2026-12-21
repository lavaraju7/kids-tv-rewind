#!/usr/bin/env python3
"""Find a Wikipedia lead picture for each show in data.json, save a small
copy under assets/posters/<id>.jpg and write posters.json with credits.

Usage: python3 tools/fetch_posters.py [site_dir]
Needs en.wikipedia.org (lookups) and upload.wikimedia.org (pictures).
Re-running skips shows that already have a picture.
"""
import io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from PIL import Image

SITE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = 'https://en.wikipedia.org/w/api.php'
UA = 'kids-tv-rewind-static-site/1.0 (poster thumbnails for a personal fan page)'
OUT = os.path.join(SITE, 'assets', 'posters')
WIDTH, HEIGHT = 180, 240  # every saved picture is this size (3:4, fits the page's tiles)
IMG_PACE = 3  # seconds between picture downloads; Wikimedia blocks bursts for ten minutes
# Matches checked by hand and found to show the wrong thing
EXCLUDE = {'batman', 'incredible-hulk', 'krypto-the-superdog'}
PACE = 4  # seconds between API calls, to stay within Wikimedia's rate limits
OK_DESC = re.compile(r'series|film|animat|televis|anime|cartoon|show|sitcom|franchise|manga|programme|program|character|comic|movie|serial|puppet', re.I)

CACHE = os.path.join(os.path.expanduser('~'), '.cache', 'kids-tv-rewind-api')

def get(params):
    params = dict(params, format='json', formatversion='2')
    url = API + '?' + urllib.parse.urlencode(params)
    import hashlib
    os.makedirs(CACHE, exist_ok=True)
    cf = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + '.json')
    if os.path.exists(cf):
        return json.load(open(cf))
    d = _fetch(url)
    json.dump(d, open(cf, 'w'))
    return d

def _fetch(url):
    for i in range(12):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except Exception as e:
            ra = getattr(e, 'headers', None) and e.headers.get('retry-after')
            wait = int(ra) + 2 if ra and ra.isdigit() else 5 + 10 * i
            print('retry', e, 'waiting', wait, file=sys.stderr); time.sleep(wait)
        finally:
            time.sleep(PACE)
    raise SystemExit('Wikipedia API unreachable')

def lookup(titles):
    """Map each asked title to (page title, thumb url, description) or None."""
    res = {}
    for i in range(0, len(titles), 50):
        print('lookup', i, 'of', len(titles), file=sys.stderr, flush=True)
        chunk = titles[i:i + 50]
        d = get({'action': 'query', 'redirects': 1, 'prop': 'pageimages|pageprops|description',
                 'piprop': 'thumbnail', 'pithumbsize': 330, 'pilicense': 'any', 'pilimit': 50,
                 'ppprop': 'disambiguation', 'titles': '|'.join(chunk)})
        q = d.get('query', {})
        hop = {}
        for k in ('normalized', 'redirects'):
            for x in q.get(k, []): hop[x['from']] = x['to']
        pages = {p['title']: p for p in q.get('pages', [])}
        for t in chunk:
            cur = t
            for _ in range(4):
                if cur in hop: cur = hop[cur]
            p = pages.get(cur)
            if not p or p.get('missing') or 'disambiguation' in p.get('pageprops', {}):
                res[t] = None; continue
            th = p.get('thumbnail', {}).get('source')
            desc = p.get('description', '')
            ok = th and OK_DESC.search(desc or 'series') and same_show(t, p['title'])
            res[t] = (p['title'], th, desc) if ok else None
        time.sleep(0.5)
    return res

def same_show(asked, got):
    a, g = norm(asked), norm(got)
    if not a or not g: return False
    if a in g or g in a: return True
    A, G = set(a.split()) - {'the', 'a', 'and', 'of'}, set(g.split()) - {'the', 'a', 'and', 'of'}
    return len(A & G) >= max(1, round(0.6 * len(A)))

def variants(s):
    t, y = s['title'], s.get('year')
    if s['type'] == 'Movie or special':
        v = ([f'{t} ({y} film)'] if y else []) + [f'{t} (film)']
    else:
        v = ([f'{t} ({y} TV series)'] if y else []) + [f'{t} (TV series)']
    return v

def norm(x):
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'\(.*?\)', '', x.lower())).strip()

def search(s):
    kind = 'film' if s['type'] == 'Movie or special' else 'television series'
    d = get({'action': 'query', 'generator': 'search', 'gsrlimit': 5,
             'gsrsearch': f"{s['title']} {s.get('year') or ''} {kind}",
             'prop': 'pageimages|pageprops|description', 'piprop': 'thumbnail',
             'pithumbsize': 330, 'pilicense': 'any', 'ppprop': 'disambiguation'})
    want = norm(s['title'])
    pages = sorted(d.get('query', {}).get('pages', []), key=lambda p: p.get('index', 99))
    for p in pages:
        if norm(p['title']) == want or norm(p['title']).startswith(want + ' '):
            th = p.get('thumbnail', {}).get('source'); desc = p.get('description', '')
            if th and 'disambiguation' not in p.get('pageprops', {}) and OK_DESC.search(desc or 'series'):
                return (p['title'], th, desc)
    return None

def reshape(im):
    """Fit any picture into one WIDTH x HEIGHT (3:4) frame. Near-portrait
    pictures are centre-cropped; wide logos and title cards are shown whole
    over a blurred, darkened copy of themselves."""
    from PIL import ImageFilter, ImageEnhance, ImageOps
    r = im.width / im.height
    if 0.6 <= r <= 0.95:
        return ImageOps.fit(im, (WIDTH, HEIGHT), Image.LANCZOS, centering=(0.5, 0.4))
    bg = ImageOps.fit(im, (WIDTH, HEIGHT), Image.LANCZOS).filter(ImageFilter.GaussianBlur(14))
    bg = ImageEnhance.Brightness(bg).enhance(0.6)
    fg = ImageOps.contain(im, (WIDTH - 8, HEIGHT - 8), Image.LANCZOS)
    bg.paste(fg, ((WIDTH - fg.width) // 2, (HEIGHT - fg.height) // 2))
    return bg

def candidates(src):
    """The given picture link, then the same file at other thumbnail sizes."""
    out = [src]
    m = re.match(r'^(https://upload\.wikimedia\.org/wikipedia/[^/]+)/thumb/(\w/\w\w/([^/]+))/\d+px-(.+)$', src)
    if m:
        base, path, name, tail = m.groups()
        out += [f'{base}/thumb/{path}/{w}px-{tail}' for w in (250, 500, 120)]
        if not name.lower().endswith(('.svg', '.webp', '.tif', '.tiff', '.pdf')): out.append(f'{base}/{path}')
    else:
        m = re.match(r'^(https://upload\.wikimedia\.org/wikipedia/[^/]+)/(\w/\w\w/([^/]+))$', src)
        if m:
            base, path, name = m.groups()
            ext = '.png' if name.lower().endswith(('.svg', '.tif', '.tiff')) else ''
            out += [f'{base}/thumb/{path}/{w}px-{name}{ext}' for w in (330, 250, 500)]
    return [u for i, u in enumerate(out) if u not in out[:i]]

def save(sid, thumb):
    # thumbnails are served from upload.wikimedia.org under the same path
    raw = None
    for url in candidates(thumb):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r: raw = r.read()
            break
        except urllib.error.HTTPError as e:
            # Wikimedia refuses some sizes of some files (429); try another size.
            if e.code not in (429, 404): raise
            time.sleep(2)
    if raw is None: raise RuntimeError('every size refused')
    im = Image.open(io.BytesIO(raw))
    im = im.convert('RGBA') if im.mode in ('P', 'LA') else im
    if im.mode == 'RGBA':
        bg = Image.new('RGB', im.size, (255, 255, 255)); bg.paste(im, mask=im.split()[-1]); im = bg
    im = reshape(im.convert('RGB'))
    im.save(os.path.join(OUT, sid + '.jpg'), 'JPEG', quality=80, optimize=True, progressive=True)
    return im.width, im.height

def main():
    os.makedirs(OUT, exist_ok=True)
    shows = [s for s in json.load(open(os.path.join(SITE, 'data.json'))) if s['type'] != 'Block or slot']
    pj = os.path.join(SITE, 'posters.json')
    posters = json.load(open(pj)) if os.path.exists(pj) else {}
    todo = [s for s in shows if s['id'] not in posters and s['id'] not in EXCLUDE]
    if os.environ.get('DOWNLOAD_ONLY'): todo = []
    found = {}
    first = lookup([s['title'] for s in todo])
    for s in todo:
        if first.get(s['title']): found[s['id']] = first[s['title']]
    rest = [s for s in todo if s['id'] not in found]
    vmap = {s['id']: variants(s) for s in rest}
    second = lookup(sorted({v for vs in vmap.values() for v in vs}))
    for s in rest:
        for v in vmap[s['id']]:
            if second.get(v): found[s['id']] = second[v]; break
    print('after title lookups:', len(found), file=sys.stderr, flush=True)
    if os.environ.get('SEARCH'):
        for s in [s for s in todo if s['id'] not in found]:
            r = search(s)
            if r: found[s['id']] = r
    # Record every match first, so the page can show the Wikimedia picture
    # until a local copy is saved.
    for s in todo:
        r = found.get(s['id'])
        if not r: continue
        page, thumb, _ = r
        thumb = re.sub(r'^https://thumb\.wikimedia\.org/', 'https://upload.wikimedia.org/', thumb.split('?')[0])
        fname = urllib.parse.unquote(thumb.split('/')[-2]) if '/thumb/' in thumb else urllib.parse.unquote(thumb.split('/')[-1])
        posters[s['id']] = {'src': thumb, 'page': 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(page.replace(' ', '_')),
                            'file': 'https://en.wikipedia.org/wiki/File:' + urllib.parse.quote(fname)}
        f = os.path.join(OUT, s['id'] + '.jpg')
        if os.path.exists(f):
            with Image.open(f) as im: posters[s['id']].update(w=im.width, h=im.height, local=True)
    json.dump(posters, open(pj, 'w'), indent=0, sort_keys=True)
    if os.environ.get('NO_DOWNLOAD'): return
    for sid, P in sorted(posters.items()):
        if P.get('local') and os.path.exists(os.path.join(OUT, sid + '.jpg')): continue
        try: w, h = save(sid, P['src'])
        except Exception as e: print('skip', sid, e, file=sys.stderr, flush=True); continue
        P.update(w=w, h=h, local=True)
        json.dump(posters, open(pj, 'w'), indent=0, sort_keys=True)
        print('saved', sid, file=sys.stderr, flush=True)
        time.sleep(IMG_PACE)
    json.dump(posters, open(pj, 'w'), indent=0, sort_keys=True)
    miss = [s['title'] for s in shows if s['id'] not in posters]
    print(f'{len(posters)} of {len(shows)} shows have a picture, {sum(1 for p in posters.values() if p.get("local"))} saved in assets')
    open(os.path.join(SITE, 'tools', 'missing.txt'), 'w').write('\n'.join(miss) + '\n')

if __name__ == '__main__':
    main()
