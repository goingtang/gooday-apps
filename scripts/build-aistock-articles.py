#!/usr/bin/env python3
"""定額存股「存股筆記」：每個交易日自動產生一篇資料文章，並依排程發佈使用案例。

輸出（AIStock/articles/）：
  {日期}.html            每日存股快報（未來 7 天除權息＋熱門高股息填息追蹤）
  case-{代稱}.html       使用案例（_queue/ 內依序每週六發佈一篇）
  img/{檔名}.png          分享預覽圖（1200×630）
  index.html             文章列表；posts.json 文章清單；feed.xml RSS

原則：所有數字直接取自官方公開資料並標示日期與來源；查不到的寫「尚未公告」，不估算；
不給買賣建議或目標價；每篇文末附「本文不構成投資建議」。

資料來源：
  證交所 OpenAPI：TWT48U_ALL（除權除息預告）、STOCK_DAY_ALL（每日收盤）
  櫃買 OpenAPI：tpex_exright_prepost（除權除息預告）、tpex_mainboard_daily_close_quotes（每日收盤）
  定額存股資料中繼（GitHub 每日存檔）：除權除息計算結果表、每日收盤資料庫

用法：python3 scripts/build-aistock-articles.py [--case] [--force]
"""
import argparse, glob, html, json, os, re, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), '..', 'AIStock', 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/AIStock/articles/'
APP = 'https://apps.apple.com/tw/app/%E5%AE%9A%E9%A1%8D%E5%AD%98%E8%82%A1/id6839198747'
WEB = 'https://steadyyield.kimtalk888.workers.dev/'
RELAY = 'https://steadyyield-proxy.kimtalk888.workers.dev/data/'
TPE = timezone(timedelta(hours=8))
UA = {'User-Agent': 'Mozilla/5.0 (gooday-apps articles)', 'Accept': 'application/json'}
# 填息追蹤：常見高股息 ETF 與金融股（只追蹤近 90 天有除息的）
WATCH = ['0056', '00878', '00919', '00929', '00713', '00915', '00918', '00939', '00940', '00934', '00936', '00946',
         '0050', '006208', '00692', '2886', '2884', '2891', '2892', '2880', '2882', '2412', '1101']
DISCLAIMER = '本文僅整理公開資料，不構成投資建議，也不是推薦任何標的。投資有風險，請自行判斷。'


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return json.loads(r.read().decode('utf-8-sig'))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (i + 1))
    raise last


def num(v):
    try:
        x = float(str(v).replace(',', '').strip())
        return x
    except (TypeError, ValueError):
        return None


def roc(s):
    """'1151208'、'115/12/08'、'115年12月08日' → date"""
    d = re.findall(r'\d+', str(s))
    if len(d) == 1 and len(d[0]) == 7:
        d = [d[0][:3], d[0][3:5], d[0][5:]]
    if len(d) < 3:
        return None
    return date(int(d[0]) + 1911, int(d[1]), int(d[2]))


def fmt_num(x, nd=2):
    if x is None:
        return '—'
    s = f'{x:,.{nd}f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


def cash_str(x):
    if x is None or x <= 0:
        return '尚未公告'
    s = f'{x:.6f}'.rstrip('0').rstrip('.')
    return f'{s} 元'


W = '一二三四五六日'
md = lambda d: f'{d.month}/{d.day}（{W[d.weekday()]}）'
esc = html.escape


# ---------- 資料 ----------
def closes():
    """最新收盤：{代號: (名稱, 收盤)}，以及資料日期（上市）"""
    out, dt = {}, None
    for r in get('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL'):
        c = num(r.get('ClosingPrice'))
        if c:
            out[r['Code'].strip()] = (r['Name'].strip(), c, 'L')
        dt = dt or roc(r.get('Date'))
    for r in get('https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes'):
        c = num(r.get('Close'))
        code = str(r.get('SecuritiesCompanyCode', '')).strip()
        if c and code and code not in out:
            out[code] = (str(r.get('CompanyName', '')).strip(), c, 'O')
    return out, dt


def upcoming(today, days=7):
    rows = []
    for r in get('https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL'):
        d = roc(r.get('Date'))
        if d and today <= d <= today + timedelta(days=days):
            rows.append({'d': d, 'code': r['Code'].strip(), 'name': r['Name'].strip(), 'kind': r.get('Exdividend', '').strip(),
                         'cash': num(r.get('CashDividend')), 'stock': num(r.get('StockDividendRatio')), 'mkt': '上市'})
    for r in get('https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost'):
        d = roc(r.get('ExRrightsExDividendDate'))
        if d and today <= d <= today + timedelta(days=days):
            rows.append({'d': d, 'code': str(r['SecuritiesCompanyCode']).strip(), 'name': str(r['CompanyName']).strip(),
                         'kind': str(r.get('ExRrightsExDividend', '')).replace('除', '').strip(), 'cash': num(r.get('CashDividend')),
                         'stock': num(r.get('StockDividendRatio')), 'mkt': '上櫃'})
    rows.sort(key=lambda x: (x['d'], x['code']))
    return rows


def exdiv_events(year):
    """GitHub 存檔的除權除息計算結果表：{代號: [(日期, 除息前收盤, 權/息)]}"""
    ev = {}
    for mkt in ('twse', 'tpex'):
        try:
            j = get(f'{RELAY}exdiv/{mkt}_{year}.json')
        except Exception:  # noqa: BLE001
            continue
        t = next((x for x in j.get('tables', []) if x.get('data')), j)
        f = t.get('fields') or []
        if not f:
            continue
        iD = f.index('資料日期') if '資料日期' in f else f.index('除權息日期')
        iC = f.index('股票代號') if '股票代號' in f else f.index('代號')
        iP, iK = f.index('除權息前收盤價'), f.index('權/息')
        for r in t['data']:
            code, d, p0 = re.sub(r'<[^>]+>', '', str(r[iC])).strip(), roc(r[iD]), num(r[iP])
            if code and d and p0:
                ev.setdefault(code, []).append((d, p0, str(r[iK]).strip()))
    return ev


def prices(code, year):
    try:
        j = get(f'{RELAY}prices/{code}/{year}.json')
        return [(date(year, int(r[0][:2]), int(r[0][2:])), r[1]) for r in j.get('d', [])]
    except Exception:  # noqa: BLE001
        return []


def fill_track(today, names):
    out = []
    ev = exdiv_events(today.year)
    if today.month <= 3:
        for k, v in exdiv_events(today.year - 1).items():
            ev.setdefault(k, []).extend(v)
    for code in WATCH:
        evs = [e for e in ev.get(code, []) if e[2] == '息' and today - timedelta(days=90) <= e[0] <= today]
        if not evs:
            continue
        d0, p0, _ = max(evs)
        px = [p for p in prices(code, d0.year) + (prices(code, today.year) if d0.year != today.year else []) if p[0] >= d0]
        if not px:
            continue
        days, filled = 0, None
        for d, c in px:
            days += 1
            if c >= p0:
                filled = (d, days)
                break
        last = px[-1]
        out.append({'code': code, 'name': names.get(code, (code,))[0], 'd0': d0, 'p0': p0, 'filled': filled, 'n': len(px), 'last': last,
                    'gap': (last[1] - p0) / p0 * 100})
        time.sleep(0.3)
    out.sort(key=lambda x: x['d0'], reverse=True)
    return out


# ---------- 圖片 ----------
def font(size, bold=True):
    from PIL import ImageFont
    cands = (['/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'] if bold else
             ['/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']) + \
        ['/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc']
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, size, index=0)
    return ImageFont.load_default()


def og_image(path, kicker, title, lines, foot):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (1200, 630), (243, 242, 242))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 14], fill=(29, 78, 137))
    d.rectangle([60, 70, 92, 102], fill=(29, 78, 137))
    for x, h, c in ((66, 10, (243, 242, 242)), (74, 18, (243, 242, 242)), (82, 26, (124, 196, 242))):
        d.rectangle([x, 98 - h, x + 5, 98], fill=c)
    d.text((108, 68), '定額存股｜存股筆記', font=font(28), fill=(29, 78, 137))
    d.text((60, 140), kicker, font=font(30, False), fill=(20, 55, 99))
    d.text((60, 185), title, font=font(62), fill=(32, 30, 29))
    y = 300
    for ln in lines[:5]:
        d.text((60, y), ln, font=font(30, False), fill=(32, 30, 29))
        y += 50
    d.line([60, 560, 1140, 560], fill=(150, 150, 150), width=2)
    d.text((60, 575), foot, font=font(22, False), fill=(90, 90, 90))
    im.save(path, optimize=True)


# ---------- 頁面 ----------
CSS = """:root{--bg:#f3f2f2;--text:#201e1d;--accent:#1d4e89;--accent-100:#e2ebf6;--line:#d7d3d3;--muted:color-mix(in srgb,#201e1d 70%,transparent)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:"Noto Sans TC",system-ui,-apple-system,sans-serif;font-size:17px;line-height:1.8}
.nav{display:flex;align-items:center;gap:16px;padding:12px clamp(16px,5vw,48px);border-bottom:2px solid color-mix(in srgb,#201e1d 40%,transparent)}
.nav a{color:inherit;text-decoration:none;font-size:15px}.brand{font-weight:800;margin-right:auto;font-size:18px}
.btn{display:inline-block;background:var(--accent);color:var(--bg)!important;text-decoration:none;font-weight:800;padding:8px 14px;font-size:15px}
main{max-width:760px;margin:0 auto;padding:32px 16px 64px}h1{font-size:clamp(28px,5vw,38px);line-height:1.25;margin:8px 0 12px}h2{font-size:22px;margin:36px 0 8px}
.meta{color:var(--muted);font-size:14px}.tag{display:inline-block;background:var(--accent-100);color:var(--accent);font-size:13px;font-weight:700;padding:2px 8px;margin-right:8px}
table{width:100%;border-collapse:collapse;font-size:15px;margin:8px 0}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:13px;color:var(--muted);font-weight:700}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.wrap{overflow-x:auto}
.note{font-size:14px;color:var(--muted)}.box{background:#fff;border:1px solid var(--line);padding:16px 18px;margin:24px 0}
.cta{background:var(--accent);color:var(--bg);padding:20px;margin-top:40px}.cta a{color:var(--bg);font-weight:800}
.disc{font-size:14px;color:var(--muted);border-top:1px solid var(--line);margin-top:32px;padding-top:12px}
figure{margin:20px 0}figure img{max-width:100%;border:1px solid var(--line)}figcaption{font-size:13px;color:var(--muted)}
ul.list{list-style:none;padding:0;margin:0}ul.list li{padding:18px 0;border-bottom:1px solid var(--line)}ul.list a{font-size:20px;font-weight:800;color:var(--text);text-decoration:none}ul.list p{margin:4px 0 0;color:var(--muted);font-size:15px}"""


def page(title, desc, url, img, body, kind='article'):
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}｜定額存股 存股筆記</title><meta name="description" content="{esc(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:site_name" content="定額存股"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image"><meta name="apple-itunes-app" content="app-id=6839198747">
<link rel="alternate" type="application/rss+xml" title="定額存股 存股筆記" href="{SITE}feed.xml">
<style>{CSS}</style></head><body>
<nav class="nav"><a class="brand" href="../">定額存股</a><a href="./">存股筆記</a><a class="btn" href="{APP}">免費下載</a></nav>
<main>{body}</main></body></html>"""


def share(url):
    return f'<p class="note">分享：<a href="https://www.facebook.com/sharer/sharer.php?u={url}">Facebook</a>　<a href="https://social-plugins.line.me/lineit/share?url={url}">LINE</a>　<a href="https://www.threads.net/intent/post?text={url}">Threads</a></p>'


CTA = f"""<div class="cta"><strong>想知道自己的持股每個月入帳多少？</strong><br>「定額存股」把持股排成 12 個月配息日曆、算好二代健保後的實領，不需註冊、資料只存在你的裝置。<br>
<a href="{APP}">在 App Store 下載</a>　·　<a href="{WEB}">直接用網頁版</a></div>"""


def daily(force=False):
    today = datetime.now(TPE).date()
    close, ddate = closes()
    if not ddate:
        print('沒有收盤資料，略過', file=sys.stderr); return None
    slug = today.isoformat()
    path = os.path.join(ROOT, f'{slug}.html')
    if os.path.exists(path) and not force:
        print(f'{slug} 已有文章，略過', file=sys.stderr); return None
    up = upcoming(today)
    names = {k: (v[0],) for k, v in close.items()}
    fills = fill_track(today, names)
    url = f'{SITE}{slug}.html'
    img = f'img/{slug}.png'

    etf = [r for r in up if re.match(r'^00', r['code'])]
    with_cash = [r for r in up if r['cash'] and r['cash'] > 0]
    pending = [r for r in up if '息' in r['kind'] and not (r['cash'] and r['cash'] > 0)]
    rows = []
    for r in up:
        c = close.get(r['code'])
        y = (r['cash'] / c[1] * 100) if (c and r['cash']) else None
        kind = r['kind'] + ('（配股）' if r['stock'] and r['stock'] > 0 else '')
        cash = cash_str(r['cash']) if '息' in r['kind'] else '不配息（除權）'
        rows.append(f"<tr><td>{md(r['d'])}</td><td>{esc(r['code'])} {esc(r['name'])}<br><span class='note'>{r['mkt']}・{esc(kind)}</span></td>"
                    f"<td class='n'>{cash}</td><td class='n'>{fmt_num(c[1]) if c else '—'}</td><td class='n'>{fmt_num(y) + '%' if y else '—'}</td></tr>")
    lead = (f"未來 7 天（{md(today)}～{md(today + timedelta(days=7))}）共有 <strong>{len(up)}</strong> 檔上市櫃股票與 ETF 除權息，其中 ETF {len(etf)} 檔"
            + f"；預告表已列出現金股利金額的有 {len(with_cash)} 檔" + (f"，另有 {len(pending)} 檔尚未公告金額" if pending else '') + '。') if up else \
        f"未來 7 天（{md(today)}～{md(today + timedelta(days=7))}）證交所與櫃買中心預告表沒有除權息標的。"
    sec1 = f"""<h2>未來 7 天除權息</h2><p>{lead}</p>
<div class="wrap"><table><tr><th>除權息日</th><th>標的</th><th>現金股利</th><th>前一交易日收盤</th><th>單次殖利率</th></tr>{''.join(rows) or '<tr><td colspan=5>無</td></tr>'}</table></div>
<p class="note">單次殖利率＝每股現金股利 ÷ 前一交易日收盤價（{ddate.month}/{ddate.day}），只計算這一次配息，不是年化殖利率。「尚未公告」表示預告表還沒有金額，本文不推估。</p>"""

    frows = []
    for f in fills:
        st = f"第 {f['filled'][1]} 個交易日填息（{md(f['filled'][0])}）" if f['filled'] else f"尚未填息（已 {f['n']} 個交易日，距除息前收盤 {f['gap']:+.2f}%）"
        frows.append(f"<tr><td>{esc(f['code'])} {esc(f['name'])}</td><td>{md(f['d0'])}</td><td class='n'>{fmt_num(f['p0'])}</td><td class='n'>{fmt_num(f['last'][1])}</td><td>{st}</td></tr>")
    sec2 = (f"""<h2>近 90 天除息的熱門高股息標的：填息了嗎？</h2>
<p>「填息」指除息後股價回到除息前一天的收盤價。以下追蹤 {len(fills)} 檔常見高股息 ETF 與金融股最近一次除息後的狀況（收盤資料至 {md(fills[0]['last'][0]) if fills else ''}）。</p>
<div class="wrap"><table><tr><th>標的</th><th>除息日</th><th>除息前收盤</th><th>最新收盤</th><th>填息狀況</th></tr>{''.join(frows)}</table></div>
<p class="note">填息天數以除息當天為第 1 個交易日、收盤價大於等於除息前收盤價為準。過去填息快慢不代表未來表現。</p>""") if fills else ''

    src = f"""<div class="box note"><strong>資料來源與日期</strong><br>
除權息預告：臺灣證券交易所 OpenAPI「除權除息預告表」（TWT48U）、證券櫃檯買賣中心 OpenAPI「除權除息預告」，擷取日 {today.isoformat()}。<br>
收盤價：臺灣證券交易所「每日收盤行情」（STOCK_DAY_ALL）、櫃買中心「上櫃股票每日收盤行情」，資料日 {ddate.isoformat()}。<br>
填息追蹤：證交所 TWT49U、櫃買「除權除息計算結果表」與每日收盤價，由定額存股每日存檔整理。<br>實際金額與日期以公司及投信公告為準。</div>"""

    title = f'每日存股快報｜{today.month}/{today.day} 除權息行事曆與填息追蹤'
    desc = f'未來 7 天共 {len(up)} 檔除權息（ETF {len(etf)} 檔）；熱門高股息 ETF 與金融股填息追蹤。資料來源：證交所、櫃買中心，收盤資料日 {ddate.isoformat()}。'
    body = f"""<p><span class="tag">每日快報</span><span class="meta">{today.isoformat()}・收盤資料日 {ddate.isoformat()}・資料來源：證交所、櫃買中心</span></p>
<h1>{esc(title)}</h1>{sec1}{sec2}{src}{CTA}{share(url)}<p class="disc">{DISCLAIMER}</p>"""
    os.makedirs(os.path.join(ROOT, 'img'), exist_ok=True)
    lines = [f'未來 7 天除權息：{len(up)} 檔（ETF {len(etf)} 檔）']
    for r in with_cash[:3]:
        lines.append(f"{md(r['d'])}  {r['code']} {r['name'][:8]}  {cash_str(r['cash'])}")
    if fills:
        n = sum(1 for f in fills if f['filled'])
        lines.append(f'熱門高股息填息追蹤：{len(fills)} 檔中 {n} 檔已填息')
    og_image(os.path.join(ROOT, img), f'{today.year}/{today.month}/{today.day}　每日存股快報', '除權息行事曆與填息追蹤', lines, '資料來源：臺灣證券交易所、證券櫃檯買賣中心｜本文不構成投資建議')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(page(title, desc, url, SITE + img, body))
    return {'slug': slug, 'file': f'{slug}.html', 'title': title, 'desc': desc, 'date': today.isoformat(), 'type': '每日快報', 'img': img}


def publish_case():
    """_queue/ 內編號最小的使用案例發佈一篇"""
    q = sorted(glob.glob(os.path.join(ROOT, '_queue', '*.json')))
    if not q:
        print('使用案例佇列是空的', file=sys.stderr); return None
    c = json.load(open(q[0], encoding='utf-8'))
    today = datetime.now(TPE).date().isoformat()
    file = f"case-{c['slug']}.html"
    url = SITE + file
    img = c.get('og') or 'img/case-default.png'
    if not c.get('og'):
        og_image(os.path.join(ROOT, f"img/case-{c['slug']}.png"), '使用案例', c['title'][:16], c.get('og_lines', []), '定額存股｜畫面為範例資料・本文不構成投資建議')
        img = f"img/case-{c['slug']}.png"
    body = f"""<p><span class="tag">使用案例</span><span class="meta">{today}</span></p><h1>{esc(c['title'])}</h1>{c['body']}{CTA}{share(url)}<p class="disc">{DISCLAIMER}</p>"""
    with open(os.path.join(ROOT, file), 'w', encoding='utf-8') as fh:
        fh.write(page(c['title'], c['desc'], url, SITE + img, body))
    os.remove(q[0])
    return {'slug': 'case-' + c['slug'], 'file': file, 'title': c['title'], 'desc': c['desc'], 'date': today, 'type': '使用案例', 'img': img}


def rebuild(posts):
    posts.sort(key=lambda p: (p['date'], p['type'] == '使用案例'), reverse=True)
    with open(os.path.join(ROOT, 'posts.json'), 'w', encoding='utf-8') as fh:
        json.dump(posts, fh, ensure_ascii=False, indent=1)
    items = ''.join(f"<li><span class='tag'>{esc(p['type'])}</span><span class='meta'>{p['date']}</span><br><a href='{p['file']}'>{esc(p['title'])}</a><p>{esc(p['desc'])}</p></li>" for p in posts[:120])
    body = f"""<h1>存股筆記</h1><p>每個交易日收盤後自動整理：未來 7 天除權息行事曆、熱門高股息標的填息追蹤；每週六分享一篇「定額存股」使用案例。所有數字取自證交所、櫃買中心公開資料並標示日期。</p>
<p class="note"><a href="feed.xml">RSS 訂閱</a></p><ul class="list">{items or '<li>文章準備中。</li>'}</ul>{CTA}<p class="disc">{DISCLAIMER}</p>"""
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page('存股筆記', '定額存股的每日除權息行事曆、填息追蹤與使用案例。資料來源：證交所、櫃買中心。', SITE, SITE + (posts[0]['img'] if posts else ''), body, 'website'))
    now = datetime.fromisoformat(posts[0]['date']).strftime('%a, %d %b %Y 18:00:00 +0800') if posts else ''  # 用最新文章日期，沒有新文章就不產生變更
    rss = ''.join(f"<item><title>{esc(p['title'])}</title><link>{SITE}{p['file']}</link><guid>{SITE}{p['file']}</guid><pubDate>{datetime.fromisoformat(p['date']).strftime('%a, %d %b %Y 18:00:00 +0800')}</pubDate><description>{esc(p['desc'])}</description></item>" for p in posts[:40])
    with open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8') as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>定額存股 存股筆記</title><link>{SITE}</link><description>每日除權息行事曆、填息追蹤與使用案例</description><language>zh-TW</language><lastBuildDate>{now}</lastBuildDate>{rss}</channel></rss>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--case', action='store_true', help='發佈一篇使用案例')
    ap.add_argument('--daily', action='store_true', help='產生每日快報（預設）')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    os.makedirs(ROOT, exist_ok=True)
    try:
        posts = json.load(open(os.path.join(ROOT, 'posts.json'), encoding='utf-8'))
    except (OSError, ValueError):
        posts = []
    new = []
    if a.case:
        new.append(publish_case())
    if a.daily or not a.case:
        new.append(daily(a.force))
    for p in filter(None, new):
        posts = [x for x in posts if x['slug'] != p['slug']] + [p]
        print('發佈：', p['title'], file=sys.stderr)
    rebuild(posts)


if __name__ == '__main__':
    main()
