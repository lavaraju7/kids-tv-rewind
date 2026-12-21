#!/usr/bin/env python3
"""Find a Wikipedia lead picture for each show in data.json, save a small
copy under assets/posters/<id>.jpg and write posters.json with credits.

Usage: python3 tools/fetch_posters.py [site_dir]
Needs en.wikipedia.org (lookups) and upload.wikimedia.org (pictures).
Re-running skips shows that already have a picture.
"""
import io, json, os, re, sys, time, urllib.parse, urllib.request
from PIL import Image

SITE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = 'https://en.wikipedia.org/w/api.php'
UA = 'kids-tv-rewind-static-site/1.0 (poster thumbnails for a personal fan page)'
OUT = os.path.join(SITE, 'assets', 'posters')
WIDTH = 160
OK_DESC = re.compile(r'series|film|animat|televis|anime|cartoon|show|sitcom|franchise|manga|programme|program|character|comic|movie|serial|puppet', re.I)

def get(params):
    params = dict(params, format='json', formatversion='2')
    url = API + '?' + urllib.parse.urlencode(params)
    for i in range(5):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except Exception as e:
            print('retry', e, file=sys.stderr); time.sleep(2 + 3 * i)
    raise SystemExit('Wikipedia API unreachable')

def lookup(titles):
    """Map each asked title to (page title, thumb url, description) or None."""
    res = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        d = get({'action': 'query', 'redirects': 1, 'prop': 'pageimages|pageprops|description',
                 'piprop': 'thumbnail', 'pithumbsize': 400, 'ppprop': 'disambiguation',
                 'titles': '|'.join(chunk)})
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
            res[t] = (p['title'], th, desc) if th and OK_DESC.search(desc or 'series') else None
        time.sleep(0.5)
    return res

def variants(s):
    t, y = s['title'], s.get('year')
    film = s['type'] == 'Movie or special'
    v = []
    if film:
        if y: v.append(f'{t} ({y} film)')
        v += [f'{t} (film)', f'{t} (animated film)']
    if y: v += [f'{t} ({y} TV series)', f'{t} ({y} animated series)']
    v += [f'{t} (TV series)', f'{t} (animated series)', f'{t} (Indian TV series)', f'{t} (anime)']
    if t.startswith('The '): v.append(t[4:])
    return v

def norm(x):
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'\(.*?\)', '', x.lower())).strip()

def search(s):
    kind = 'film' if s['type'] == 'Movie or special' else 'television series'
    d = get({'action': 'query', 'list': 'search', 'srlimit': 5,
             'srsearch': f"{s['title']} {s.get('year') or ''} {kind}"})
    want = norm(s['title'])
    for h in d.get('query', {}).get('search', []):
        if norm(h['title']) == want or norm(h['title']).startswith(want + ' '):
            r = lookup([h['title']]).get(h['title'])
            if r: return r
    return None

def save(sid, thumb):
    req = urllib.request.Request(thumb, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r: raw = r.read()
    im = Image.open(io.BytesIO(raw))
    im = im.convert('RGBA') if im.mode in ('P', 'LA') else im
    if im.mode == 'RGBA':
        bg = Image.new('RGB', im.size, (255, 255, 255)); bg.paste(im, mask=im.split()[-1]); im = bg
    im = im.convert('RGB')
    if im.width > WIDTH: im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
    im.save(os.path.join(OUT, sid + '.jpg'), 'JPEG', quality=78, optimize=True, progressive=True)
    return im.width, im.height

def main():
    os.makedirs(OUT, exist_ok=True)
    shows = [s for s in json.load(open(os.path.join(SITE, 'data.json'))) if s['type'] != 'Block or slot']
    pj = os.path.join(SITE, 'posters.json')
    posters = json.load(open(pj)) if os.path.exists(pj) else {}
    todo = [s for s in shows if s['id'] not in posters]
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
    for s in [s for s in todo if s['id'] not in found]:
        r = search(s)
        if r: found[s['id']] = r
        time.sleep(0.3)
    for s in todo:
        r = found.get(s['id'])
        if not r: continue
        page, thumb, _ = r
        try: w, h = save(s['id'], thumb)
        except Exception as e: print('skip', s['id'], e, file=sys.stderr); continue
        fname = urllib.parse.unquote(thumb.split('/')[-2]) if '/thumb/' in thumb else urllib.parse.unquote(thumb.split('/')[-1])
        posters[s['id']] = {'w': w, 'h': h, 'page': 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(page.replace(' ', '_')),
                            'file': 'https://en.wikipedia.org/wiki/File:' + urllib.parse.quote(fname)}
        time.sleep(0.2)
    json.dump(posters, open(pj, 'w'), indent=0, sort_keys=True)
    miss = [s['title'] for s in shows if s['id'] not in posters]
    print(f'{len(posters)} of {len(shows)} shows have a picture')
    open(os.path.join(SITE, 'tools', 'missing.txt'), 'w').write('\n'.join(miss) + '\n')

if __name__ == '__main__':
    main()
