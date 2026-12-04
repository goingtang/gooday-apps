#!/usr/bin/env python3
"""藥伴「照顧筆記」：每天從佇列發佈一篇圖文文章（用藥安全、照顧指南、使用教學、情境示範）。

輸出（medbuddy/articles/）：
  {代稱}.html        文章頁
  img/{代稱}.png      分享預覽圖（1200×630）
  index.html         文章列表；posts.json 文章清單；feed.xml RSS

佇列：medbuddy/articles/_queue/NNNN-代稱.json（4 位數編號），依檔名排序，每次發佈一篇（發佈後從佇列移除）。
每篇 JSON：{"slug","type","title","desc","og_lines":[...],"body":"<p>…</p>"}
  type 只能是：用藥安全、照顧指南、使用教學、情境示範
  body 可用 <figure><img src="img/app-*.jpg"></figure> 放 App 截圖（img/ 內已備好）

原則：只寫藥伴真的有的功能；完整版功能要標明；不寫療效、不給診斷或用藥建議；
不編造數據、使用者見證；情境示範一律標示為虛構情境。

用法：python3 scripts/build-medbuddy-articles.py [--publish] [--force]
  --publish  從佇列發佈一篇（同一天已發佈過就略過，除非 --force）
  不加參數   只重建列表與 RSS
"""
import argparse, glob, html, json, os, sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), '..', 'medbuddy', 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/medbuddy/articles/'
LANDING = 'https://goingtang.github.io/gooday-apps/medbuddy/'
APP = 'https://apps.apple.com/tw/app/id6835411517'
TPE = timezone(timedelta(hours=8))
TYPES = ('用藥安全', '照顧指南', '使用教學', '情境示範')
DISCLAIMER = '本文為一般資訊分享，不提供診斷或用藥建議；藥名與劑量請以藥袋和醫囑為準，用藥問題請洽醫師或藥師。'
esc = html.escape

GREEN, CREAM, INK, ORANGE, MINT = (47, 107, 79), (250, 246, 238), (42, 38, 32), (181, 78, 34), (221, 239, 228)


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
    im = Image.new('RGB', (1200, 630), CREAM)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 16], fill=GREEN)
    icon = os.path.join(ROOT, '..', 'favicon.png')
    if os.path.exists(icon):
        ic = Image.open(icon).convert('RGBA').resize((64, 64))
        im.paste(ic, (60, 56), ic)
    d.text((140, 66), '藥伴｜照顧筆記', font=font(32), fill=GREEN)
    tw = d.textlength(kind, font=font(28))
    d.rounded_rectangle([1140 - tw - 36, 62, 1140, 110], radius=24, fill=GREEN)
    d.text((1140 - tw - 18, 68), kind, font=font(28), fill=(255, 255, 255))
    y = 160
    for ln in wrap(d, title, font(58), 1080, 3):
        d.text((60, y), ln, font=font(58), fill=INK)
        y += 78
    y += 16
    for ln in lines[:3]:
        for sub in wrap(d, ln, font(30, False), 1080, 1):
            d.text((60, y), sub, font=font(30, False), fill=(74, 67, 58))
            y += 46
    d.line([60, 560, 1140, 560], fill=(210, 202, 190), width=2)
    d.text((60, 576), '長輩按一下「我吃了」，家人就知道｜App Store 搜尋「藥伴」', font=font(24, False), fill=(106, 98, 88))
    im.save(path, optimize=True)


# ---------- 頁面 ----------
CSS = """:root{--bg:#FAF6EE;--surface:#fff;--text:#2A2620;--muted:#6A6258;--green:#2F6B4F;--mint:#DDEFE4;--line:#E3DACB;--orange:#B54E22}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:"Noto Sans TC","PingFang TC",system-ui,-apple-system,sans-serif;font-size:18px;line-height:1.85}
a{color:var(--green)}.nav{display:flex;align-items:center;gap:16px;padding:12px clamp(16px,5vw,48px);background:var(--surface);border-bottom:1px solid var(--line)}
.nav a{color:inherit;text-decoration:none;font-size:16px;min-height:44px;display:inline-flex;align-items:center}.brand{font-weight:900;margin-right:auto;font-size:20px;gap:8px}
.brand img{width:32px;height:32px;border-radius:8px}.btn{background:var(--green);color:#fff!important;font-weight:800;padding:0 16px;border-radius:999px}
main{max-width:760px;margin:0 auto;padding:32px 16px 64px}h1{font-size:clamp(28px,5vw,38px);line-height:1.3;margin:8px 0 16px}h2{font-size:23px;margin:36px 0 8px}
.meta{color:var(--muted);font-size:15px}.tag{display:inline-block;background:var(--mint);color:var(--green);font-size:14px;font-weight:800;padding:2px 10px;border-radius:999px;margin-right:8px}
.note{font-size:15px;color:var(--muted)}.box{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:16px 20px;margin:24px 0}
.box.full{border-color:var(--green)}.box.story{border-left:6px solid var(--green)}
.cta{background:var(--green);color:#fff;padding:22px;border-radius:20px;margin-top:40px}.cta a{color:#fff;font-weight:800}
.disc{font-size:14px;color:var(--muted);border-top:1px solid var(--line);margin-top:32px;padding-top:12px}
figure{margin:24px 0;text-align:center}figure img{max-width:min(300px,80%);height:auto;border-radius:20px;border:1px solid var(--line);box-shadow:0 8px 24px rgba(47,107,79,.12)}
figcaption{font-size:14px;color:var(--muted);margin-top:6px}ol li,ul li{margin:6px 0}
ul.list{list-style:none;padding:0;margin:0}ul.list li{padding:20px 0;border-bottom:1px solid var(--line)}ul.list a{font-size:21px;font-weight:800;color:var(--text);text-decoration:none}ul.list p{margin:4px 0 0;color:var(--muted);font-size:16px}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}.filters a{min-height:44px;display:inline-flex;align-items:center;padding:0 14px;border-radius:999px;border:1px solid var(--line);background:var(--surface);color:var(--text);text-decoration:none;font-size:15px}
@media (prefers-color-scheme:dark){:root{--bg:#171513;--surface:#211E1B;--text:#F2EDE4;--muted:#B7AE9F;--green:#7CC39C;--mint:#24382D;--line:#3A342D}.btn{color:#171513!important}.cta{color:#171513}.cta a{color:#171513}}"""


def page(title, desc, url, img, body, kind='article'):
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}｜藥伴 照顧筆記</title><meta name="description" content="{esc(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:site_name" content="藥伴"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image"><meta name="apple-itunes-app" content="app-id=6835411517">
<link rel="icon" type="image/png" href="../favicon.png"><link rel="apple-touch-icon" href="../apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="藥伴 照顧筆記" href="{SITE}feed.xml">
<style>{CSS}</style></head><body>
<nav class="nav"><a class="brand" href="../"><img src="../favicon.png" alt="">藥伴</a><a href="./">照顧筆記</a><a class="btn" href="{APP}">免費下載</a></nav>
<main>{body}</main></body></html>"""


def share(url):
    return (f'<p class="note">分享：<a href="https://www.facebook.com/sharer/sharer.php?u={url}">Facebook</a>　'
            f'<a href="https://social-plugins.line.me/lineit/share?url={url}">LINE</a>　<a href="https://www.threads.net/intent/post?text={url}">Threads</a></p>')


CTA = f"""<div class="cta"><strong>爸媽有沒有吃藥，不用再打電話問。</strong><br>「藥伴」到點提醒長輩，吃完按一下「我吃了」，家人就知道。不需註冊、沒有廣告，iPhone／iPad 免費下載。<br>
<a href="{APP}">在 App Store 下載</a>　·　<a href="{LANDING}">看藥伴介紹</a></div>"""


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
    story = '<p class="note">※ 以下為虛構的情境示範，用來說明使用方式，不是真實使用者的經驗。</p>' if c['type'] == '情境示範' else ''
    body = f"""<p><span class="tag">{esc(c['type'])}</span><span class="meta">{today}</span></p><h1>{esc(c['title'])}</h1>{story}{c['body']}{CTA}{share(url)}<p class="disc">{DISCLAIMER}</p>"""
    with open(os.path.join(ROOT, file), 'w', encoding='utf-8') as fh:
        fh.write(page(c['title'], c['desc'], url, SITE + img, body))
    os.remove(q[0])
    return {'slug': c['slug'], 'file': file, 'title': c['title'], 'desc': c['desc'], 'date': today, 'type': c['type'], 'img': img}


def rebuild(posts):
    posts.sort(key=lambda p: p['date'], reverse=True)
    with open(os.path.join(ROOT, 'posts.json'), 'w', encoding='utf-8') as fh:
        json.dump(posts, fh, ensure_ascii=False, indent=1)
    items = ''.join(f"<li data-type='{esc(p['type'])}'><span class='tag'>{esc(p['type'])}</span><span class='meta'>{p['date']}</span><br>"
                    f"<a href='{p['file']}'>{esc(p['title'])}</a><p>{esc(p['desc'])}</p></li>" for p in posts[:200])
    filters = '<nav class="filters" aria-label="文章分類"><a href="#" data-f="">全部</a>' + ''.join(f'<a href="#{t}" data-f="{t}">{t}</a>' for t in TYPES) + '</nav>'
    js = """<script>(function(){function f(){var t=decodeURIComponent(location.hash.slice(1));document.querySelectorAll('ul.list li').forEach(function(li){li.hidden=!!t&&li.dataset.type!==t});}window.addEventListener('hashchange',f);f();})();</script>"""
    body = f"""<h1>照顧筆記</h1><p>每天一篇，分享長輩用藥安全、家人照顧的小方法，以及「藥伴」的使用教學與情境示範。</p>
{filters}<p class="note"><a href="feed.xml">RSS 訂閱</a></p><ul class="list">{items or '<li>文章準備中。</li>'}</ul>{CTA}<p class="disc">{DISCLAIMER}</p>{js}"""
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page('照顧筆記', '藥伴的照顧筆記：長輩用藥安全、家人照顧小方法、App 使用教學與情境示範，每天一篇。', SITE,
                      SITE + posts[0]['img'] if posts else LANDING + 'og-image.png', body, 'website'))
    # 用最新文章的日期當更新時間：沒有新文章時檔案不變，不會產生空提交
    now = datetime.fromisoformat(posts[0]['date']).strftime('%a, %d %b %Y 18:20:00 +0800') if posts else 'Thu, 01 Jan 2026 00:00:00 +0800'
    rss = ''.join(f"<item><title>{esc(p['title'])}</title><link>{SITE}{p['file']}</link><guid>{SITE}{p['file']}</guid>"
                  f"<pubDate>{datetime.fromisoformat(p['date']).strftime('%a, %d %b %Y 18:20:00 +0800')}</pubDate><description>{esc(p['desc'])}</description></item>"
                  for p in posts[:40])
    with open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8') as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>藥伴 照顧筆記</title><link>{SITE}</link>'
                 f'<description>長輩用藥安全、家人照顧小方法與藥伴使用教學</description><language>zh-TW</language><lastBuildDate>{now}</lastBuildDate>{rss}</channel></rss>')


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
