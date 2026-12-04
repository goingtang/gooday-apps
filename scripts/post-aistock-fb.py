#!/usr/bin/env python3
"""把「存股筆記」新文章發到 Facebook 粉絲專頁「定額存股」（Graph API，連結貼文，預覽圖取自文章 og:image）。

需要 GitHub Secret：FB_PAGE_TOKEN（粉專的長期存取權杖，權限 pages_manage_posts、pages_read_engagement）。
沒有權杖時直接略過，不影響文章發佈。已發過的文章記在 AIStock/articles/fb-posted.json，不會重複發。
只發最近 3 天內的新文章（避免第一次啟用時把舊文章一次全貼上去）。
"""
import json, os, sys, urllib.parse, urllib.request
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(__file__), '..', 'AIStock', 'articles')
SITE = 'https://goingtang.github.io/gooday-apps/AIStock/articles/'
PAGE_ID = os.environ.get('FB_PAGE_ID', '1435215526344869')  # 定額存股
APP = 'https://apps.apple.com/tw/app/%E5%AE%9A%E9%A1%8D%E5%AD%98%E8%82%A1/id6839198747'
WEB = 'https://steadyyield.kimtalk888.workers.dev/'
TAGS = {'每日快報': '#存股 #除權息 #填息 #高股息ETF #定額存股', '使用案例': '#存股 #定期定額 #高股息ETF #定額存股'}


def message(p):
    return (f"{p['title']}\n\n{p['desc']}\n\n👉 閱讀全文：{SITE}{p['file']}\n\n"
            f"📱 定額存股 App（免費）：{APP}\n💻 網頁版：{WEB}\n\n"
            f"本文僅整理公開資料，不構成投資建議。\n\n{TAGS.get(p['type'], '#存股 #定額存股')}")


def main():
    token = os.environ.get('FB_PAGE_TOKEN', '').strip()
    if not token:
        print('沒有 FB_PAGE_TOKEN，略過 Facebook 發文', file=sys.stderr); return
    posts = json.load(open(os.path.join(ROOT, 'posts.json'), encoding='utf-8'))
    log_path = os.path.join(ROOT, 'fb-posted.json')
    try:
        done = json.load(open(log_path, encoding='utf-8'))
    except (OSError, ValueError):
        done = {}
    since = (date.today() - timedelta(days=3)).isoformat()
    todo = sorted([p for p in posts if p['slug'] not in done and p['date'] >= since], key=lambda p: (p['date'], p['type'] != '使用案例'))
    failed = False
    for p in todo:
        body = urllib.parse.urlencode({'message': message(p), 'link': SITE + p['file'], 'access_token': token}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(f'https://graph.facebook.com/{PAGE_ID}/feed', data=body), timeout=60) as r:
                res = json.loads(r.read().decode())
            done[p['slug']] = {'post_id': res.get('id'), 'date': p['date']}
            print('已發到 Facebook：', p['title'], res.get('id'), file=sys.stderr)
        except urllib.error.HTTPError as e:
            failed = True
            print('Facebook 發文失敗：', p['title'], e.code, e.read().decode()[:300], file=sys.stderr)
    with open(log_path, 'w', encoding='utf-8') as fh:
        json.dump(done, fh, ensure_ascii=False, indent=1)
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()
