#!/usr/bin/env python3
"""PetPal 寵物日記「毛孩照護筆記」：把一篇文章（JSON）轉成網頁，並更新文章列表、RSS 與分享預覽圖。

佇列流程（目前使用）：
  - Claude 每週把寫好的文章 JSON 放進 petpal/articles/_queue/NNNN-代稱.json（4 位數編號，依發佈順序），維持約 10 篇。
  - GitHub Actions（.github/workflows/petpal-articles.yml）每天台灣時間 19:47 執行 --publish，取編號最小的一篇發佈，
    網頁上線後用 fb 欄位的文字分享到 Facebook 粉專（需要 repo secret PETPAL_FB_PAGE_TOKEN）。
  檢查佇列格式：python3 scripts/build-petpal-articles.py --check-queue
  手動加一篇：  python3 scripts/build-petpal-articles.py --add 文章.json [--date YYYY-MM-DD]
  全部重建：    python3 scripts/build-petpal-articles.py --rebuild

文章 JSON 欄位：
  slug      英文小寫與連字號，例如 "chocolate-holidays"
  type      "照護知識"、"使用案例" 或 "功能介紹"
  title     標題（40 字內）
  desc      摘要（120 字內，用於列表與分享）
  og_lines  分享圖上的 1～3 行重點（每行 22 字內）
  shot      選填：App 畫面 today／health／meds／sos／toxic／expense，會插在 <!--shot--> 位置（沒有標記就放在第一段之後）
  body      內文 HTML，只能用 p h2 h3 ul ol li strong em br a figure figcaption img div table tr th td blockquote
  sources   照護知識必填：[{"name": "來源名稱", "url": "https://…"}]
  fb        佇列文章必填：Facebook 貼文全文（150–350 字），文章網址的位置寫 {url}

輸出（petpal/articles/）：{日期}-{slug}.html、img/{日期}-{slug}.png、_src/{日期}-{slug}.json、index.html、posts.json、feed.xml
"""
import argparse, html, json, os, re, sys
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', 'petpal', 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/petpal/articles/'
HOME = 'https://goingtang.github.io/gooday-apps/petpal/'
APP = 'https://apps.apple.com/app/id6835049340'
TPE = timezone(timedelta(hours=8))
TYPES = ('照護知識', '使用案例', '功能介紹')
SHOTS = {
    'today': '今天頁：今日照護打卡與家人輪值',
    'health': '健康頁：體重變化與疫苗提醒',
    'meds': '用藥打卡：到時間提醒，打卡就記好',
    'sos': '緊急求助：主治醫院、夜間急診與急救步驟',
    'toxic': '有毒查詢：依狗、貓、兔、鳥分級',
    'expense': '花費記帳：每月支出與分類',
}
DISCLAIMER = '本文為一般照護資訊，整理自公開資料，不能取代獸醫的專業判斷。毛孩身體不適或有疑問時，請盡快聯絡獸醫。'
ALLOWED = {
    'p': {'class'}, 'h2': set(), 'h3': set(), 'ul': set(), 'ol': set(), 'li': set(), 'strong': set(), 'em': set(), 'br': set(),
    'a': {'href'}, 'figure': set(), 'figcaption': set(), 'img': {'src', 'alt', 'width', 'loading'}, 'div': {'class'},
    'table': set(), 'tr': set(), 'th': set(), 'td': set(), 'blockquote': set(),
}
esc = lambda s: html.escape(str(s), quote=True)


class Check(HTMLParser):
    def __init__(self):
        super().__init__(); self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED:
            self.errors.append(f'不允許的標籤 <{tag}>'); return
        for k, v in attrs:
            if k not in ALLOWED[tag]:
                self.errors.append(f'<{tag}> 不允許屬性 {k}')
            elif k == 'href' and not re.match(r'^https://', v or ''):
                self.errors.append(f'連結必須是 https：{v}')
            elif k == 'src' and not re.match(r'^img/[\w.-]+$', v or ''):
                self.errors.append(f'圖片只能用 img/ 內的檔案：{v}')
            elif k == 'class' and v not in ('box', 'note', 'box note'):
                self.errors.append(f'不允許的 class：{v}')

    def handle_comment(self, data):
        if data.strip() != 'shot':
            self.errors.append('內文不可有註解（<!--shot--> 除外）')


def validate(a):
    err = []
    for k in ('slug', 'type', 'title', 'desc', 'og_lines', 'body'):
        if not a.get(k):
            err.append(f'缺少欄位 {k}')
    if err:
        return err
    if not re.match(r'^[a-z0-9]+(-[a-z0-9]+)*$', a['slug']) or len(a['slug']) > 60:
        err.append('slug 只能用英文小寫、數字與連字號')
    if a['type'] not in TYPES:
        err.append(f'type 必須是 {"、".join(TYPES)}')
    if len(a['title']) > 40:
        err.append('title 超過 40 字')
    if len(a['desc']) > 120:
        err.append('desc 超過 120 字')
    if not (1 <= len(a['og_lines']) <= 3) or any(len(x) > 22 for x in a['og_lines']):
        err.append('og_lines 要 1～3 行，每行 22 字內')
    if a.get('shot') and a['shot'] not in SHOTS:
        err.append(f'shot 必須是 {"／".join(SHOTS)}')
    if a['type'] == '照護知識':
        src = a.get('sources') or []
        if not src or any(not s.get('name') or not re.match(r'^https://', s.get('url', '')) for s in src):
            err.append('照護知識必須附 sources（名稱與 https 網址）')
    if 'fb' in a and (not isinstance(a['fb'], str) or '{url}' not in a['fb'] or not (100 <= len(a['fb']) <= 450)):
        err.append('fb 要是 100～450 字的文字，並包含 {url}')
    c = Check(); c.feed(a['body']); c.close(); err += c.errors
    return err


# ---------- 分享預覽圖（1200×630） ----------
def font(size, bold=True):
    from PIL import ImageFont
    cands = (['/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc'] if bold else
             ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc']) + \
        ['/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc']
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    raise SystemExit('找不到中文字型（請安裝 fonts-noto-cjk 或 fonts-wqy-zenhei）')


def wrap(d, text, f, width, max_lines):
    lines, cur = [], ''
    for ch in text:
        if d.textlength(cur + ch, font=f) > width:
            lines.append(cur); cur = ch
        else:
            cur += ch
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]; lines[-1] = lines[-1][:-1] + '…'
    return lines


def og_image(path, kind, title, lines):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (1200, 630), (247, 240, 230))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1200, 14], fill=(196, 96, 47))
    icon = os.path.join(ROOT, 'img', 'icon.png')
    if os.path.exists(icon):
        ic = Image.open(icon).convert('RGBA').resize((72, 72))
        mask = Image.new('L', (72, 72), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, 71, 71], 16, fill=255)
        im.paste(ic, (60, 50), mask)
    d.text((150, 62), 'PetPal 寵物日記｜毛孩照護筆記', font=font(30), fill=(59, 47, 40))
    tf = font(30, False)
    tw = d.textlength(kind, font=tf)
    d.rounded_rectangle([60, 156, 60 + tw + 32, 204], 24, fill=(246, 220, 207))
    d.text((76, 160), kind, font=tf, fill=(160, 68, 42))
    y = 226
    for ln in wrap(d, title, font(58), 1080, 2):
        d.text((60, y), ln, font=font(58), fill=(43, 34, 29)); y += 78
    y += 14
    for ln in lines[:3]:
        d.ellipse([62, y + 16, 74, y + 28], fill=(126, 156, 120))
        d.text((90, y), ln, font=font(30, False), fill=(79, 66, 57)); y += 48
    d.text((60, 578), 'goingtang.github.io/gooday-apps/petpal', font=font(22, False), fill=(110, 93, 81))
    d.text((1140 - d.textlength('iPhone 免費下載', font=font(24)), 575), 'iPhone 免費下載', font=font(24), fill=(196, 96, 47))
    im.save(path, optimize=True)


# ---------- 網頁 ----------
CSS = """:root{--bg:#F7F0E6;--card:#FFFCF7;--ink:#3B2F28;--sub:#6E5D51;--line:#EADDCB;--accent:#9E4A22;--soft:#F6DCCF;--sage:#4E6B49}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#1F1A16;--card:#2A231E;--ink:#F3EADF;--sub:#C9B9A8;--line:#3E342C;--accent:#F0A27A;--soft:#3A2A22;--sage:#9DBD97}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.85 -apple-system,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif}
.nav{max-width:760px;margin:0 auto;padding:14px 16px;display:flex;gap:16px;align-items:center;border-bottom:1px solid var(--line)}
.nav a{color:inherit;text-decoration:none;font-size:15px}.brand{font-weight:800;margin-right:auto;font-size:18px;display:flex;align-items:center;gap:8px}
.brand img{width:28px;height:28px;border-radius:7px}
.btn{display:inline-block;background:var(--accent);color:var(--card)!important;text-decoration:none;font-weight:800;padding:8px 16px;border-radius:999px;font-size:15px}
main{max-width:760px;margin:0 auto;padding:28px 16px 64px}h1{font-size:clamp(26px,5vw,36px);line-height:1.3;margin:8px 0 12px}
h2{font-size:22px;margin:34px 0 8px}h3{font-size:18px;margin:24px 0 4px}a{color:var(--accent)}
.meta{color:var(--sub);font-size:14px}.tag{display:inline-block;background:var(--soft);color:var(--accent);font-size:13px;font-weight:700;padding:2px 10px;border-radius:999px;margin-right:8px}
.note{font-size:14px;color:var(--sub)}.box{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px;margin:24px 0}
table{width:100%;border-collapse:collapse;font-size:15px;margin:8px 0}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
figure{margin:24px 0;text-align:center}figure img{max-width:100%;border-radius:18px;border:1px solid var(--line)}figcaption{font-size:13px;color:var(--sub)}
blockquote{margin:16px 0;padding:4px 16px;border-left:4px solid var(--line);color:var(--sub)}
.cover{width:100%;border-radius:16px;border:1px solid var(--line);margin:8px 0 4px}
.cta{background:var(--accent);color:var(--card);padding:20px 22px;border-radius:18px;margin-top:40px}.cta a{color:var(--card);font-weight:800}
.share a{margin-right:14px;font-size:15px}.disc{font-size:14px;color:var(--sub);border-top:1px solid var(--line);margin-top:32px;padding-top:12px}
ul.list{list-style:none;padding:0;margin:0}ul.list li{display:flex;gap:16px;padding:18px 0;border-bottom:1px solid var(--line)}
ul.list img{width:168px;height:88px;object-fit:cover;border-radius:12px;border:1px solid var(--line);flex:none}
ul.list a{font-size:19px;font-weight:800;color:var(--ink);text-decoration:none;line-height:1.4}ul.list p{margin:4px 0 0;color:var(--sub);font-size:15px}
@media (max-width:520px){ul.list li{flex-direction:column}ul.list img{width:100%;height:auto}}"""

NAV = f"""<header class="nav"><a class="brand" href="{HOME}"><img src="img/icon.png" alt="">PetPal 寵物日記</a><a href="./">照護筆記</a><a class="btn" href="{APP}">免費下載</a></header>"""
CTA = f"""<div class="cta"><strong>用 PetPal 寵物日記記下毛孩的每一天</strong><br>餵食、疫苗、用藥提醒一次記好，家人一起照顧；緊急時一鍵找醫院、查有毒食物。不用註冊，資料只存在你的手機。<br><br><a href="{APP}">在 App Store 免費下載（iPhone）</a>　·　<a href="{HOME}">了解更多</a></div>"""


def page(title, desc, url, img, body):
    return f"""<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}｜PetPal 寵物日記</title><meta name="description" content="{esc(desc)}">
<meta property="og:type" content="article"><meta property="og:site_name" content="PetPal 寵物日記"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="zh_TW">
<meta name="twitter:card" content="summary_large_image"><link rel="canonical" href="{url}"><link rel="icon" href="img/icon.png">
<link rel="alternate" type="application/rss+xml" title="PetPal 毛孩照護筆記" href="{SITE}feed.xml">
<style>{CSS}</style></head><body>{NAV}<main>{body}</main></body></html>
"""


def share(url):
    u = esc(url)
    return (f'<p class="share">分享：<a href="https://www.facebook.com/sharer/sharer.php?u={u}">Facebook</a>'
            f'<a href="https://social-plugins.line.me/lineit/share?url={u}">LINE</a>'
            f'<a href="https://www.threads.net/intent/post?text={u}">Threads</a></p>')


def render(a, day):
    name = f'{day}-{a["slug"]}'
    url = f'{SITE}{name}.html'
    body = a['body']
    if a.get('shot'):
        fig = (f'<figure><img src="img/app-{a["shot"]}.jpg" alt="{esc(SHOTS[a["shot"]])}" width="300" loading="lazy">'
               f'<figcaption>{esc(SHOTS[a["shot"]])}（畫面為範例資料）</figcaption></figure>')
        body = body.replace('<!--shot-->', fig, 1) if '<!--shot-->' in body else body.replace('</p>', '</p>' + fig, 1)
    src = ''
    if a.get('sources'):
        src = '<div class="box note"><strong>參考資料</strong><br>' + '<br>'.join(
            f'<a href="{esc(s["url"])}">{esc(s["name"])}</a>' for s in a['sources']) + '</div>'
    head = (f'<p><span class="tag">{esc(a["type"])}</span><span class="meta">{day}・PetPal 寵物日記</span></p>'
            f'<h1>{esc(a["title"])}</h1><img class="cover" src="img/{name}.png" alt="">')
    html_ = page(a['title'], a['desc'], url, f'{SITE}img/{name}.png',
                 head + body + src + CTA + share(url) + f'<p class="disc">{DISCLAIMER}</p>')
    return name, url, html_


def rebuild_lists(posts):
    posts.sort(key=lambda p: (p['date'], p['slug']), reverse=True)
    with open(os.path.join(ROOT, 'posts.json'), 'w', encoding='utf-8') as f:
        json.dump(posts, f, ensure_ascii=False, indent=1)
    items = ''.join(
        f'<li><a href="{esc(p["file"])}"><img src="{esc(p["img"])}" alt="" loading="lazy"></a><div><span class="tag">{esc(p["type"])}</span>'
        f'<span class="meta">{esc(p["date"])}</span><br><a href="{esc(p["file"])}">{esc(p["title"])}</a><p>{esc(p["desc"])}</p></div></li>'
        for p in posts)
    intro = ('<h1>毛孩照護筆記</h1><p class="meta">照護小知識、PetPal 使用案例與功能介紹。照護資訊整理自公開的獸醫參考資料並附上來源，'
             '僅供參考，不能取代獸醫的專業判斷。</p>')
    desc = '毛孩照護小知識、PetPal 寵物日記使用案例與功能介紹，每天更新。'
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(page('毛孩照護筆記', desc, SITE, f'{HOME}og-image.png',
                     intro + f'<ul class="list">{items}</ul>' + CTA + f'<p class="disc">{DISCLAIMER}</p>'))
    now = datetime.now(TPE).strftime('%a, %d %b %Y %H:%M:%S +0800')
    rss = ''.join(f'<item><title>{esc(p["title"])}</title><link>{SITE}{esc(p["file"])}</link><guid>{SITE}{esc(p["file"])}</guid>'
                  f'<description>{esc(p["desc"])}</description><pubDate>{datetime.fromisoformat(p["date"]).strftime("%a, %d %b %Y")} 19:00:00 +0800</pubDate></item>'
                  for p in posts[:30])
    with open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8') as f:
        f.write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>PetPal 毛孩照護筆記</title><link>{SITE}</link>'
                f'<description>{esc(desc)}</description><language>zh-TW</language><lastBuildDate>{now}</lastBuildDate>{rss}</channel></rss>\n')


def load_posts():
    p = os.path.join(ROOT, 'posts.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []


def build_one(a, day):
    name, url, html_ = render(a, day)
    os.makedirs(os.path.join(ROOT, 'img'), exist_ok=True); os.makedirs(os.path.join(ROOT, '_src'), exist_ok=True)
    og_image(os.path.join(ROOT, 'img', f'{name}.png'), a['type'], a['title'], a['og_lines'])
    with open(os.path.join(ROOT, f'{name}.html'), 'w', encoding='utf-8') as f:
        f.write(html_)
    with open(os.path.join(ROOT, '_src', f'{name}.json'), 'w', encoding='utf-8') as f:
        json.dump(a, f, ensure_ascii=False, indent=1)
    return name, url


QUEUE = os.path.join(ROOT, '_queue')


def queue_files():
    return sorted(f for f in os.listdir(QUEUE) if re.match(r'^\d{4}-[a-z0-9-]+\.json$', f)) if os.path.isdir(QUEUE) else []


def check_queue(posts):
    used = {p['slug'] for p in posts}
    bad = 0
    for f in queue_files():
        try:
            a = json.load(open(os.path.join(QUEUE, f), encoding='utf-8'))
        except Exception as e:  # noqa: BLE001
            print(f'{f}：不是合法 JSON（{e}）'); bad += 1; continue
        errs = validate(a)
        if 'fb' not in a:
            errs.append('缺少 fb')
        if a.get('slug') in used:
            errs.append(f'slug {a.get("slug")} 重複')
        used.add(a.get('slug'))
        print(f'{f}：' + ('OK　' + a['type'] + '｜' + a['title'] if not errs else '有誤 ' + '；'.join(errs)))
        bad += bool(errs)
    print(f'佇列共 {len(queue_files())} 篇，有誤 {bad} 篇')
    return bad


def add(a, day, posts):
    name, url = build_one(a, day)
    posts.append({'slug': a['slug'], 'file': f'{name}.html', 'title': a['title'], 'desc': a['desc'], 'date': day,
                  'type': a['type'], 'img': f'img/{name}.png'})
    rebuild_lists(posts)
    return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--add', help='文章 JSON 檔')
    ap.add_argument('--date', help='發佈日期（預設今天，台灣時間）')
    ap.add_argument('--rebuild', action='store_true')
    ap.add_argument('--publish', action='store_true', help='從 _queue 發佈一篇；輸出 JSON {url, fb}')
    ap.add_argument('--check-queue', action='store_true')
    o = ap.parse_args()
    posts = load_posts()
    day = o.date or datetime.now(TPE).date().isoformat()
    if o.check_queue:
        sys.exit(1 if check_queue(posts) else 0)
    if o.rebuild:
        for p in posts:
            a = json.load(open(os.path.join(ROOT, '_src', p['file'].replace('.html', '.json')), encoding='utf-8'))
            build_one(a, p['date'])
        rebuild_lists(posts); print('已重建', len(posts), '篇'); return
    if o.publish:
        if any(p['date'] == day for p in posts):
            print(f'{day} 已有文章，略過', file=sys.stderr); return
        for f in queue_files():
            path = os.path.join(QUEUE, f)
            a = json.load(open(path, encoding='utf-8'))
            errs = validate(a) + ([f'slug {a.get("slug")} 已用過'] if any(p['slug'] == a.get('slug') for p in posts) else [])
            if errs:
                print(f'{f} 有誤，略過：' + '；'.join(errs), file=sys.stderr); continue
            url = add(a, day, posts)
            os.remove(path)
            print(json.dumps({'url': url, 'title': a['title'], 'fb': a.get('fb', '').replace('{url}', url)}, ensure_ascii=False))
            return
        print('佇列沒有可發佈的文章', file=sys.stderr); return
    if not o.add:
        ap.error('請指定 --add、--publish、--check-queue 或 --rebuild')
    a = json.load(open(o.add, encoding='utf-8'))
    errs = validate(a)
    if errs:
        print('文章格式有誤：\n- ' + '\n- '.join(errs), file=sys.stderr); sys.exit(2)
    if any(p['slug'] == a['slug'] for p in posts):
        print(f'slug {a["slug"]} 已用過，請換一個', file=sys.stderr); sys.exit(2)
    print(add(a, day, posts))


if __name__ == '__main__':
    main()
