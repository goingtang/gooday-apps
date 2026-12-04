#!/usr/bin/env python3
"""BucketGuard「存錢筆記」：每天從佇列發佈一篇圖文文章（使用情境示範、功能教學、理財觀念）。

輸出（bucket/articles/）：
  {代稱}.html        文章頁
  img/{代稱}.png      分享預覽圖（1200×630）
  index.html         文章列表；posts.json 文章清單；feed.xml RSS
另外會更新宣傳頁 bucket/index.html 裡的「最新文章」區塊（標記之間的內容；
標記不見時，例如宣傳頁被重新上傳，會自動插回頁尾前）。

佇列：bucket/articles/_queue/NNNN-代稱.json（4 位數編號），依檔名排序，每次發佈一篇（發佈後從佇列移除）。
每篇 JSON：{"slug","type","title","desc","og_lines":[...],"body":"<p>…</p>"}
  type 只能是：情境示範、功能教學、理財觀念
  body 可用 <figure><img src="img/app-*.jpg"></figure> 放 App 截圖（img/ 內已備好）

寫作原則：只寫 BucketGuard 真的有的功能；數字要可查證並標來源，查不到就不寫；
情境示範一律標示為虛構情境，不寫成真實使用者見證；不給買賣建議、不寫個股與目標價；
文末固定附「本文不構成投資建議」。

用法：python3 scripts/build-bucket-articles.py [--publish] [--force]
  --publish  從佇列發佈一篇（同一天已發佈過就略過，除非 --force）
  不加參數   只重建列表、RSS 與宣傳頁區塊
"""
import argparse, glob, html, json, os, re, sys
from datetime import datetime, timedelta, timezone

BASE = os.path.join(os.path.dirname(__file__), '..', 'bucket')
ROOT = os.path.join(BASE, 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/bucket/articles/'
LANDING = 'https://goingtang.github.io/gooday-apps/bucket/'
APP = 'https://apps.apple.com/tw/app/bucketguard-%E5%AD%98%E9%8C%A2%E6%A1%B6%E7%AE%A1%E5%AE%B6/id6838331474'
ICON = os.path.join(BASE, '..', 'bucketguard', 'icon.png')
TPE = timezone(timedelta(hours=8))
TYPES = ('情境示範', '功能教學', '理財觀念')
DISCLAIMER = ('本文為一般資訊分享，不構成投資建議。BucketGuard 是記帳與提醒工具，不提供投資、稅務或法律建議，'
              '也不會代你轉帳或取消任何訂閱；稅務與扣款資訊請以主管機關及各服務官方公告為準。')
esc = html.escape

GREEN, BG, INK, ORANGE, MINT = (11, 107, 76), (243, 242, 242), (32, 30, 29), (184, 69, 10), (224, 243, 234)


# ---------- 分享預覽圖 ----------
def font(size, bold=True):
    from PIL import ImageFont
    cands = (['/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'] if bold else
             ['/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']) + \
        ['/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc']
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, size, index=0)
    return ImageFont.load_default()


def wrap(draw, text, f, width, max_lines):
    """依實際字寬斷行（中文逐字、英數不拆字）"""
    tokens, buf = [], ''
    for ch in text:
        if ch.isascii() and ch not in ' ':
            buf += ch
        else:
            if buf:
                tokens.append(buf); buf = ''
            tokens.append(ch)
    if buf:
        tokens.append(buf)
    lines, cur = [], ''
    for t in tokens:
        if draw.textlength(cur + t, font=f) > width and cur:
            lines.append(cur.rstrip()); cur = t.lstrip()
        else:
            cur += t
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + '…'
    return lines


def og_image(path, kind, title, lines):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (1200, 630), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 16], fill=ORANGE if kind == '情境示範' else GREEN)
    if os.path.exists(ICON):
        ic = Image.open(ICON).convert('RGB').resize((64, 64))
        im.paste(ic, (60, 56))
    d.text((140, 66), 'BucketGuard｜存錢筆記', font=font(32), fill=GREEN)
    tw = d.textlength(kind, font=font(28))
    d.rectangle([1140 - tw - 36, 62, 1140, 110], fill=GREEN)
    d.text((1140 - tw - 18, 68), kind, font=font(28), fill=(255, 255, 255))
    y = 160
    for ln in wrap(d, title, font(58), 1080, 3):
        d.text((60, y), ln, font=font(58), fill=INK)
        y += 78
    y += 16
    for ln in lines[:3]:
        for sub in wrap(d, ln, font(30, False), 1080, 1):
            d.text((60, y), sub, font=font(30, False), fill=(74, 70, 68))
            y += 46
    d.line([60, 560, 1140, 560], fill=(200, 196, 196), width=2)
    d.text((60, 576), '看見真正能花的錢，別讓試用偷偷扣款｜App Store 搜尋「BucketGuard」', font=font(24, False), fill=(100, 96, 94))
    im.save(path, optimize=True)


# ---------- 頁面（配色與宣傳頁一致） ----------
CSS = """:root{--bg:#f3f2f2;--surface:#fff;--text:#201e1d;--muted:#5f5a58;--accent:#0b6b4c;--mint:#e0f3ea;--line:#d7d3d3;--warn:#b8450a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:"Archivo","Noto Sans TC","PingFang TC",system-ui,-apple-system,sans-serif;font-size:18px;line-height:1.85;text-wrap:pretty}
a{color:var(--accent);text-underline-offset:3px}.nav{display:flex;align-items:center;gap:clamp(10px,3vw,16px);padding:12px clamp(14px,5vw,48px);border-bottom:2px solid color-mix(in srgb,var(--text) 40%,transparent)}
.nav{flex-wrap:nowrap}.nav a{color:inherit;text-decoration:none;font-size:15px;min-height:44px;display:inline-flex;align-items:center;white-space:nowrap}.brand{font-weight:800;margin-right:auto;font-size:18px;gap:10px}
.brand img{width:32px;height:32px;border-radius:7px}.btn{background:var(--accent);color:var(--bg)!important;font-weight:800;padding:0 16px}
main{max-width:760px;margin:0 auto;padding:32px 16px 64px}h1{font-size:clamp(28px,5vw,40px);line-height:1.25;letter-spacing:-.01em;margin:8px 0 16px}h2{font-size:23px;line-height:1.35;margin:36px 0 8px}
.meta{color:var(--muted);font-size:15px;font-variant-numeric:tabular-nums}.tag{display:inline-block;background:var(--mint);color:var(--accent);font-size:14px;font-weight:800;padding:2px 10px;margin-right:8px}
.tag.story{background:#fbe9df;color:var(--warn)}.note{font-size:15px;color:var(--muted)}
.box{background:var(--surface);border:1px solid var(--line);padding:16px 20px;margin:24px 0}.box.story{border-left:6px solid var(--warn)}.box.tip{border-left:6px solid var(--accent)}
table{width:100%;border-collapse:collapse;font-size:16px;margin:16px 0;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:14px;color:var(--muted)}
.scroll{overflow-x:auto}.cta{background:var(--accent);color:var(--bg);padding:24px;margin-top:40px}.cta a{color:var(--bg);font-weight:800}
.disc{font-size:14px;color:var(--muted);border-top:1px solid var(--line);margin-top:32px;padding-top:12px}
figure{margin:24px 0;text-align:center}figure img{max-width:min(300px,80%);height:auto;border:1px solid var(--line);border-radius:24px;box-shadow:0 10px 28px rgba(11,107,76,.14)}
figcaption{font-size:14px;color:var(--muted);margin-top:6px}ol li,ul li{margin:6px 0}
ul.list{list-style:none;padding:0;margin:0}ul.list li{padding:20px 0;border-bottom:1px solid var(--line)}ul.list a{font-size:21px;font-weight:800;color:var(--text);text-decoration:none}ul.list a:hover{color:var(--accent)}ul.list p{margin:4px 0 0;color:var(--muted);font-size:16px}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}.filters a{min-height:44px;display:inline-flex;align-items:center;padding:0 14px;border:1px solid var(--line);background:var(--surface);color:var(--text);text-decoration:none;font-size:15px}
@media (prefers-color-scheme:dark){:root{--bg:#161514;--surface:#211f1e;--text:#f1eeec;--muted:#b3acaa;--accent:#5fc79c;--mint:#1d3329;--line:#3a3634;--warn:#f0935c}.tag.story{background:#3a241a}}"""


def page(title, desc, url, img, body, kind='article'):
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}｜BucketGuard 存錢筆記</title><meta name="description" content="{esc(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:site_name" content="BucketGuard 存錢桶管家"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image"><meta name="apple-itunes-app" content="app-id=6838331474">
<link rel="icon" type="image/png" href="../../bucketguard/favicon.png">
<link rel="alternate" type="application/rss+xml" title="BucketGuard 存錢筆記" href="{SITE}feed.xml">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@400;600;800&display=swap">
<style>{CSS}</style></head><body>
<nav class="nav"><a class="brand" href="../"><img src="../../bucketguard/icon.png" alt="">BucketGuard</a><a href="./">存錢筆記</a><a class="btn" href="{APP}">下載 App</a></nav>
<main>{body}</main></body></html>"""


def share(url):
    return (f'<p class="note">分享：<a href="https://www.facebook.com/sharer/sharer.php?u={url}">Facebook</a>　'
            f'<a href="https://social-plugins.line.me/lineit/share?url={url}">LINE</a>　<a href="https://www.threads.net/intent/post?text={url}">Threads</a></p>')


CTA = f"""<div class="cta"><strong>先存再花，每一筆都守得住。</strong><br>「BucketGuard 存錢桶管家」把大額支出分桶預留，算出真正能花的錢；試用到期前 24 小時提醒你取消。不用註冊、不連結銀行，資料只存在手機。<br>
<a href="{APP}">在 App Store 下載（iPhone）</a>　·　<a href="{LANDING}">看功能介紹</a></div>"""


def publish(force=False, posts=()):
    today = datetime.now(TPE).date().isoformat()
    if not force and any(p['date'] == today for p in posts):
        print(f'{today} 已發佈過文章，略過', file=sys.stderr); return None
    q = sorted(glob.glob(os.path.join(ROOT, '_queue', '*.json')))
    if not q:
        print('文章佇列是空的', file=sys.stderr); return None
    c = json.load(open(q[0], encoding='utf-8'))
    for k in ('slug', 'type', 'title', 'desc', 'body'):
        if not c.get(k):
            raise SystemExit(f'{os.path.basename(q[0])} 缺少欄位 {k}')
    if c['type'] not in TYPES:
        raise SystemExit(f"{os.path.basename(q[0])} 的 type 必須是 {TYPES}")
    file = f"{c['slug']}.html"
    if os.path.exists(os.path.join(ROOT, file)) and not force:
        raise SystemExit(f'{file} 已存在，請換 slug')
    url = SITE + file
    img = f"img/{c['slug']}.png"
    os.makedirs(os.path.join(ROOT, 'img'), exist_ok=True)
    og_image(os.path.join(ROOT, img), c['type'], c['title'], c.get('og_lines', []))
    is_story = c['type'] == '情境示範'
    story = '<p class="note">※ 以下為虛構的情境示範，人物與金額都是示範用，用來說明使用方式，不是真實使用者的經驗。</p>' if is_story else ''
    body = (f"""<p><span class="tag{' story' if is_story else ''}">{esc(c['type'])}</span><span class="meta">{today}</span></p>"""
            f"""<h1>{esc(c['title'])}</h1>{story}{c['body']}{CTA}{share(url)}<p class="disc">{DISCLAIMER}</p>""")
    with open(os.path.join(ROOT, file), 'w', encoding='utf-8') as fh:
        fh.write(page(c['title'], c['desc'], url, SITE + img, body))
    os.remove(q[0])
    return {'slug': c['slug'], 'file': file, 'title': c['title'], 'desc': c['desc'], 'date': today, 'type': c['type'], 'img': img}


# ---------- 宣傳頁的「最新文章」區塊 ----------
START, END = '<!-- bucket-articles:start -->', '<!-- bucket-articles:end -->'


def landing_block(posts):
    items = ''.join(
        f"""<a href="articles/{p['file']}" style="flex:1 1 280px;display:block;text-decoration:none;color:inherit;border-top:2px solid var(--color-divider);padding:18px 0">"""
        f"""<span style="display:block;font-size:13px;font-weight:800;color:var(--color-accent);font-feature-settings:'tnum' 1">{esc(p['type'])}　{p['date']}</span>"""
        f"""<span style="display:block;font-family:var(--font-heading);font-weight:var(--font-heading-weight);font-size:21px;line-height:1.35;margin-top:6px">{esc(p['title'])}</span>"""
        f"""<span style="display:block;font-size:15px;line-height:1.7;margin-top:6px;color:color-mix(in srgb,var(--color-text) 72%,transparent)">{esc(p['desc'])}</span></a>"""
        for p in posts[:3])
    return f"""{START}
<div id="articles" style="max-width:1200px;margin:0 auto;padding:clamp(40px,6vw,72px) clamp(20px,5vw,72px)">
  <div style="display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:12px 24px;margin-bottom:20px">
    <h2 style="font-family:var(--font-heading);font-weight:var(--font-heading-weight);font-size:clamp(28px,3.4vw,44px);line-height:1.15;margin:0">存錢筆記</h2>
    <a href="articles/" style="font-size:15px;font-weight:800;color:var(--color-accent)">看全部文章</a>
  </div>
  <p style="font-size:16px;line-height:1.7;margin:0 0 20px;max-width:40em;color:color-mix(in srgb,var(--color-text) 80%,transparent)">每天一篇：使用情境示範、功能教學與理財觀念。</p>
  <div style="display:flex;flex-wrap:wrap;gap:0 32px">{items}</div>
</div>
{END}"""


def update_landing(posts):
    path = os.path.join(BASE, 'index.html')
    if not os.path.exists(path) or not posts:
        return
    s = open(path, encoding='utf-8').read()
    block = landing_block(posts)
    if START in s and END in s:
        new = re.sub(re.escape(START) + r'.*?' + re.escape(END), lambda m: block, s, count=1, flags=re.S)
    else:
        # 宣傳頁被重新上傳、標記不見時：插在頁尾（含 <footer> 的外層 div）之前
        i = s.rfind('<footer')
        j = s.rfind('<div', 0, i) if i > 0 else -1
        if j < 0:
            print('找不到宣傳頁頁尾，略過「最新文章」區塊', file=sys.stderr); return
        new = s[:j] + block + '\n\n' + s[j:]
    # 導覽列加「文章」連結（只加一次）
    if 'href="articles/"' not in new.split('</nav>')[0]:
        new = new.replace('<a href="#privacy" style="white-space:nowrap">隱私</a>',
                          '<a href="#privacy" style="white-space:nowrap">隱私</a>\n  <a href="articles/" style="white-space:nowrap">文章</a>', 1)
    if new != s:
        open(path, 'w', encoding='utf-8').write(new)


def rebuild(posts):
    posts.sort(key=lambda p: (p['date'], p['slug']), reverse=True)
    with open(os.path.join(ROOT, 'posts.json'), 'w', encoding='utf-8') as fh:
        json.dump(posts, fh, ensure_ascii=False, indent=1)
    items = ''.join(f"<li data-type='{esc(p['type'])}'><span class='tag{' story' if p['type'] == '情境示範' else ''}'>{esc(p['type'])}</span><span class='meta'>{p['date']}</span><br>"
                    f"<a href='{p['file']}'>{esc(p['title'])}</a><p>{esc(p['desc'])}</p></li>" for p in posts[:300])
    filters = '<nav class="filters" aria-label="文章分類"><a href="#" data-f="">全部</a>' + ''.join(f'<a href="#{t}" data-f="{t}">{t}</a>' for t in TYPES) + '</nav>'
    js = """<script>(function(){function f(){var t=decodeURIComponent(location.hash.slice(1));document.querySelectorAll('ul.list li').forEach(function(li){li.hidden=!!t&&li.dataset.type!==t});}window.addEventListener('hashchange',f);f();})();</script>"""
    body = f"""<h1>存錢筆記</h1><p>每天一篇，分享分桶存錢、訂閱與試用管理的做法，以及 BucketGuard 的功能教學與使用情境示範。</p>
{filters}<p class="note"><a href="feed.xml">RSS 訂閱</a></p><ul class="list">{items or '<li>文章準備中。</li>'}</ul>{CTA}<p class="disc">{DISCLAIMER}</p>{js}"""
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page('存錢筆記', 'BucketGuard 存錢筆記：分桶存錢、訂閱與試用管理的做法，功能教學與使用情境示範，每天一篇。', SITE,
                      SITE + posts[0]['img'] if posts else LANDING + 'og-image.png', body, 'website'))
    # 用最新文章的日期當更新時間：沒有新文章時檔案不變，不會產生空提交
    now = datetime.fromisoformat(posts[0]['date']).strftime('%a, %d %b %Y 12:10:00 +0800') if posts else 'Thu, 01 Jan 2026 00:00:00 +0800'
    rss = ''.join(f"<item><title>{esc(p['title'])}</title><link>{SITE}{p['file']}</link><guid>{SITE}{p['file']}</guid>"
                  f"<pubDate>{datetime.fromisoformat(p['date']).strftime('%a, %d %b %Y 12:10:00 +0800')}</pubDate><description>{esc(p['desc'])}</description></item>"
                  for p in posts[:40])
    with open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8') as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>BucketGuard 存錢筆記</title><link>{SITE}</link>'
                 f'<description>分桶存錢、訂閱與試用管理，以及 BucketGuard 的功能教學</description><language>zh-TW</language><lastBuildDate>{now}</lastBuildDate>{rss}</channel></rss>')
    update_landing(posts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--publish', action='store_true', help='從佇列發佈一篇')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    os.makedirs(os.path.join(ROOT, '_queue'), exist_ok=True)
    try:
        posts = json.load(open(os.path.join(ROOT, 'posts.json'), encoding='utf-8'))
    except (OSError, ValueError):
        posts = []
    if a.publish:
        p = publish(a.force, posts)
        if p:
            posts = [x for x in posts if x['slug'] != p['slug']] + [p]
            print('發佈：', p['title'], file=sys.stderr)
    rebuild(posts)
    left = len(glob.glob(os.path.join(ROOT, '_queue', '*.json')))
    print(f'佇列剩 {left} 篇', file=sys.stderr)


if __name__ == '__main__':
    main()
