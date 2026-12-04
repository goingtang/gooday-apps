#!/usr/bin/env python3
"""孝親合作「照顧筆記」：每天從 _queue/ 發佈一篇圖文文章（照顧小知識、使用情境、App 技巧）。

輸出（carecircle/articles/）：
  {slug}.html        文章頁
  img/{slug}.png     分享預覽圖（1200×630，Facebook、LINE 預覽用）
  img/app/*.jpg      App 畫面（文章內圖片）
  index.html         文章列表；posts.json 文章清單；feed.xml RSS

佇列：_queue/NN-slug.json，依檔名順序每天發一篇（同一天不重複發）。欄位：
  slug、type（照顧小知識／使用情境／App 技巧）、title、desc、og_lines（預覽圖 2～3 行）、
  shot（預覽圖右側的 App 畫面，img/app/ 內檔名，可省略）、body（HTML）、sources（[[名稱, 網址], ...]，可省略）

原則：健康資訊只寫有公開來源的內容並附連結，不寫診斷或治療建議；
使用情境是虛構的情境示範（標明「情境示範」），不是真實使用者見證。

用法：python3 scripts/build-carecircle-articles.py [--force] [--rebuild]
"""
import argparse, glob, html, json, os, sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), '..', 'carecircle', 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/carecircle/articles/'
APP = 'https://apps.apple.com/tw/app/id6835491412'
TPE = timezone(timedelta(hours=8))
DISCLAIMER = '本文為一般照護資訊，不構成醫療建議；長輩身體不適或用藥調整，請依醫師、藥師指示。緊急狀況請撥打 119。'
esc = html.escape
TEAL, INK, BG = (15, 118, 110), (31, 42, 46), (250, 249, 245)


def font(size, bold=True):
    from PIL import ImageFont
    for p in (['/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'] if bold else ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']) + \
            ['/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc']:
        if os.path.exists(p):
            return ImageFont.truetype(p, size, index=0)
    return ImageFont.load_default()


def wrap(d, text, f, width):
    lines, cur = [], ''
    for ch in text:
        if d.textlength(cur + ch, font=f) > width:
            lines.append(cur); cur = ch
        else:
            cur += ch
    return lines + ([cur] if cur else [])


def og_image(path, kicker, title, lines, shot=None):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (1200, 630), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 12], fill=TEAL)
    textw = 1120 if not shot else 760
    d.rounded_rectangle([60, 56, 104, 100], 12, fill=TEAL)
    d.text((82, 78), '孝', font=font(26), fill=(255, 255, 255), anchor='mm')
    d.text((120, 60), '孝親合作｜照顧筆記', font=font(28), fill=TEAL)
    d.text((60, 140), kicker, font=font(30, False), fill=TEAL)
    y = 190
    for ln in wrap(d, title, font(54), textw)[:3]:
        d.text((60, y), ln, font=font(54), fill=INK); y += 72
    y += 16
    for ln in lines[:3]:
        d.text((60, y), ln, font=font(28, False), fill=(79, 95, 100)); y += 44
    if shot and os.path.exists(os.path.join(ROOT, 'img', 'app', shot)):
        s = Image.open(os.path.join(ROOT, 'img', 'app', shot)).convert('RGB')
        s = s.resize((300, int(s.height * 300 / s.width)))
        frame = Image.new('RGB', (s.width + 20, 600), (27, 34, 37))
        frame.paste(s.crop((0, 0, s.width, 580)), (10, 10))
        mask = Image.new('L', frame.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, frame.width, frame.height + 40], 36, fill=255)
        im.paste(frame, (850, 60), mask)
    d.rectangle([0, 600, 1200, 630], fill=TEAL)
    d.text((60, 615), '兄弟姊妹一起照顧長輩・App Store 搜尋「孝親合作」', font=font(18, False), fill=(255, 255, 255), anchor='lm')
    im.save(path, optimize=True)


CSS = """:root{--bg:#faf9f5;--card:#fff;--text:#1f2a2e;--muted:#4f5f64;--line:#e6e1d8;--accent:#0f766e;--accent-100:#e0f2ef}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--card:#1c2024;--text:#eef2f2;--muted:#b4bfc3;--line:#2a3036;--accent:#5eead4;--accent-100:#14302c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:17px;line-height:1.85}
a{color:var(--accent)}.nav{display:flex;align-items:center;gap:16px;padding:12px clamp(16px,5vw,48px);border-bottom:1px solid var(--line);background:var(--card)}
.nav a{color:inherit;text-decoration:none;font-size:15px}.brand{font-weight:800;margin-right:auto;font-size:18px;display:flex;align-items:center;gap:8px}.brand img{width:28px;height:28px;border-radius:7px}
.btn{display:inline-block;background:var(--accent);color:var(--bg)!important;text-decoration:none;font-weight:800;padding:8px 14px;border-radius:999px;font-size:15px}
main{max-width:760px;margin:0 auto;padding:32px 16px 64px}h1{font-size:clamp(26px,5vw,36px);line-height:1.3;margin:8px 0 12px}h2{font-size:21px;margin:36px 0 8px}
.meta{color:var(--muted);font-size:14px}.tag{display:inline-block;background:var(--accent-100);color:var(--accent);font-size:13px;font-weight:700;padding:2px 10px;border-radius:999px;margin-right:8px}
.box{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px;margin:24px 0}.demo{font-size:14px;color:var(--muted)}
figure{margin:24px 0;text-align:center}figure img{max-width:min(100%,320px);border-radius:24px;border:1px solid var(--line)}figcaption{font-size:13px;color:var(--muted);margin-top:6px}
.cta{background:var(--accent);color:var(--bg);padding:20px;border-radius:16px;margin-top:40px}.cta a{color:var(--bg);font-weight:800}
.src{font-size:14px;color:var(--muted)}.src li{margin:2px 0}.disc{font-size:14px;color:var(--muted);border-top:1px solid var(--line);margin-top:32px;padding-top:12px}
.note{font-size:14px;color:var(--muted)}ul.list{list-style:none;padding:0;margin:0}ul.list li{display:flex;gap:16px;padding:18px 0;border-bottom:1px solid var(--line)}
ul.list img{width:120px;height:63px;object-fit:cover;border-radius:8px;border:1px solid var(--line);flex:none}ul.list a{font-size:19px;font-weight:800;color:var(--text);text-decoration:none}ul.list p{margin:4px 0 0;color:var(--muted);font-size:15px}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}.filters button{font:inherit;font-size:14px;padding:6px 14px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--text);cursor:pointer;min-height:36px}.filters button[aria-pressed=true]{background:var(--accent);color:var(--bg);border-color:var(--accent)}"""


def page(title, desc, url, img, body, kind='article'):
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}｜孝親合作 照顧筆記</title><meta name="description" content="{esc(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:site_name" content="孝親合作"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image"><meta name="apple-itunes-app" content="app-id=6835491412">
<link rel="icon" href="../../caresync/icon.png"><link rel="alternate" type="application/rss+xml" title="孝親合作 照顧筆記" href="{SITE}feed.xml">
<style>{CSS}</style></head><body>
<nav class="nav"><a class="brand" href="../"><img src="../../caresync/icon.png" alt="">孝親合作</a><a href="./">照顧筆記</a><a class="btn" href="{APP}">免費下載</a></nav>
<main>{body}</main></body></html>"""


def share(url):
    return f'<p class="note">分享：<a href="https://www.facebook.com/sharer/sharer.php?u={url}">Facebook</a>　<a href="https://social-plugins.line.me/lineit/share?url={url}">LINE</a>　<a href="https://www.threads.net/intent/post?text={url}">Threads</a></p>'


CTA = f"""<div class="cta"><strong>兄弟姊妹一起照顧爸媽，可以不用那麼累。</strong><br>「孝親合作」把血壓血糖、排班認領、照護日誌、共同帳本整理在同一個 App。不用註冊，資料只存在手機，沒有廣告。<br>
<a href="{APP}">在 App Store 免費下載</a></div>"""


def render(c, today):
    url = SITE + c['slug'] + '.html'
    img = f"img/{c['slug']}.png"
    og_image(os.path.join(ROOT, img), c['type'], c['title'], c.get('og_lines', []), c.get('shot'))
    demo = '<p class="demo">※ 本文為情境示範，人物與情節為虛構，App 畫面為範例資料。</p>' if c['type'] == '使用情境' else ''
    src = ''
    if c.get('sources'):
        src = '<h2>資料來源</h2><ul class="src">' + ''.join(f'<li><a href="{esc(u)}">{esc(n)}</a></li>' for n, u in c['sources']) + '</ul>'
    body = f"""<p><span class="tag">{esc(c['type'])}</span><span class="meta">{today}</span></p><h1>{esc(c['title'])}</h1>{demo}{c['body']}{src}{CTA}{share(url)}<p class="disc">{DISCLAIMER}</p>"""
    with open(os.path.join(ROOT, c['slug'] + '.html'), 'w', encoding='utf-8') as fh:
        fh.write(page(c['title'], c['desc'], url, SITE + img, body))
    return {'slug': c['slug'], 'file': c['slug'] + '.html', 'title': c['title'], 'desc': c['desc'], 'date': today, 'type': c['type'], 'img': img}


def publish(posts, force=False):
    today = datetime.now(TPE).date().isoformat()
    if not force and any(p['date'] == today for p in posts):
        print('今天已經發過了', file=sys.stderr); return None
    q = sorted(glob.glob(os.path.join(ROOT, '_queue', '*.json')))
    if not q:
        print('文章佇列是空的', file=sys.stderr); return None
    c = json.load(open(q[0], encoding='utf-8'))
    p = render(c, today)
    os.makedirs(os.path.join(ROOT, '_published'), exist_ok=True)
    os.replace(q[0], os.path.join(ROOT, '_published', os.path.basename(q[0])))
    return p


def rebuild(posts):
    posts.sort(key=lambda p: p['date'], reverse=True)
    with open(os.path.join(ROOT, 'posts.json'), 'w', encoding='utf-8') as fh:
        json.dump(posts, fh, ensure_ascii=False, indent=1)
    types = ['全部'] + sorted({p['type'] for p in posts})
    btns = ''.join(f'<button type="button" aria-pressed="{str(t == "全部").lower()}" data-t="{esc(t)}">{esc(t)}</button>' for t in types)
    items = ''.join(f"<li data-t='{esc(p['type'])}'><img src='{p['img']}' alt='' loading='lazy'><div><span class='tag'>{esc(p['type'])}</span><span class='meta'>{p['date']}</span><br><a href='{p['file']}'>{esc(p['title'])}</a><p>{esc(p['desc'])}</p></div></li>" for p in posts[:200])
    js = """<script>document.querySelectorAll('.filters button').forEach(b=>b.onclick=()=>{document.querySelectorAll('.filters button').forEach(x=>x.setAttribute('aria-pressed',x===b));document.querySelectorAll('ul.list li').forEach(li=>li.hidden=b.dataset.t!=='全部'&&li.dataset.t!==b.dataset.t)})</script>"""
    body = f"""<h1>照顧筆記</h1><p>每天一篇：照顧長輩的小知識、兄弟姊妹分工的使用情境，以及孝親合作 App 的使用技巧。健康資訊都附上官方來源。</p>
<div class="filters" role="group" aria-label="文章分類">{btns}</div><ul class="list">{items or '<li>第一篇文章準備中，明天見。</li>'}</ul>{CTA}<p class="note"><a href="feed.xml">RSS 訂閱</a></p><p class="disc">{DISCLAIMER}</p>{js}"""
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page('照顧筆記', '孝親合作的照顧小知識、使用情境與 App 技巧，每天一篇。', SITE, SITE + (posts[0]['img'] if posts else 'img/cover.png'), body, 'website'))
    now = datetime.now(TPE).strftime('%a, %d %b %Y %H:%M:%S +0800')
    rss = ''.join(f"<item><title>{esc(p['title'])}</title><link>{SITE}{p['file']}</link><guid>{SITE}{p['file']}</guid><pubDate>{datetime.fromisoformat(p['date']).strftime('%a, %d %b %Y 09:00:00 +0800')}</pubDate><description>{esc(p['desc'])}</description></item>" for p in posts[:40])
    with open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8') as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>孝親合作 照顧筆記</title><link>{SITE}</link><description>照顧長輩的小知識、使用情境與 App 技巧</description><language>zh-TW</language><lastBuildDate>{now}</lastBuildDate>{rss}</channel></rss>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true', help='今天已發過也再發一篇')
    ap.add_argument('--rebuild', action='store_true', help='只重建列表，不發新文章')
    a = ap.parse_args()
    os.makedirs(os.path.join(ROOT, 'img'), exist_ok=True)
    try:
        posts = json.load(open(os.path.join(ROOT, 'posts.json'), encoding='utf-8'))
    except (OSError, ValueError):
        posts = []
    if not a.rebuild:
        p = publish(posts, a.force)
        if p:
            posts = [x for x in posts if x['slug'] != p['slug']] + [p]
            print('發佈：', p['title'], file=sys.stderr)
    rebuild(posts)


if __name__ == '__main__':
    main()
