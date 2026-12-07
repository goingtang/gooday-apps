#!/usr/bin/env python3
"""把 BucketGuard「存錢筆記」當天的新文章發到 Facebook 粉絲專頁。

需要兩個環境變數（放在 GitHub repo secrets）：
  FB_PAGE_ID     粉絲專頁編號
  FB_PAGE_TOKEN  粉絲專頁存取權杖（長期；repo secret 名稱是 FB_PAGE_TOKEN2，FB_PAGE_TOKEN 是「定額存股」粉專的）
沒設定就直接略過。每天最多發一則；發過的記在 bucket/articles/_fb_posted.json。
"""
import datetime
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
ART = ROOT / "bucket" / "articles"
STATE = ART / "_fb_posted.json"
BASE = "https://goingtang.github.io/gooday-apps/bucket/articles/"
TAGS = "#BucketGuard #存錢桶管家 #存錢 #理財 #訂閱管理"


def main() -> int:
    page, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not page or not token:
        print("未設定 FB_PAGE_ID／FB_PAGE_TOKEN，略過 Facebook 發文")
        return 0

    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
    posts = json.loads((ART / "posts.json").read_text(encoding="utf-8"))
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else []
    if any(s.get("date") == today for s in state):
        print("今天已發過 Facebook 貼文")
        return 0
    done = {s["slug"] for s in state}
    todo = [p for p in posts if p["date"] == today and p["slug"] not in done]
    if not todo:
        print("今天沒有新文章")
        return 0
    post = todo[0]
    link = BASE + post["file"]

    # 等 GitHub Pages 部署完成，Facebook 才抓得到預覽圖
    for _ in range(30):
        try:
            with urllib.request.urlopen(link, timeout=20) as r:
                if r.status == 200:
                    break
        except urllib.error.URLError:
            pass
        time.sleep(20)
    else:
        print("文章網址尚未上線，這次先不發", file=sys.stderr)
        return 1

    message = f"【{post['type']}】{post['title']}\n\n{post['desc']}\n\n👉 全文：{link}\n\n{TAGS}\n\n本文不構成投資建議。"
    data = urllib.parse.urlencode({"message": message, "link": link, "access_token": token}).encode()
    try:
        with urllib.request.urlopen(f"https://graph.facebook.com/{page}/feed", data=data, timeout=60) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode() or "{}").get("error", {})
        print(f"Facebook 發文失敗：{err.get('message')}（code {err.get('code')}）", file=sys.stderr)
        return 1

    state.insert(0, {"slug": post["slug"], "date": today, "post_id": res.get("id", "")})
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("已發佈：", post["title"], res.get("id", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
