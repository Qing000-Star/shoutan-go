#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E11 第一步：抓「网上怎么评价这位棋手的棋风」。

走 360 搜索（本机可达；Bing 对该批中文名返回的是单字结果、百度要过验证）。
每个棋手查「<名> 棋风」，取结果标题+摘要，按关键词归类，原始片段落盘备查。
"""
import json
import os
import re
import subprocess
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
WEB = os.path.join(WORK, "_web")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120 Safari/537.36")

PLAYERS = ["武宫正树", "赵治勋", "小林光一", "大竹英雄", "加藤正夫", "林海峰", "聂卫平",
           "马晓春", "李昌镐", "李世石", "刘昌赫", "曹薰铉", "依田纪基", "张栩", "井山裕太",
           "山下敬吾", "朴廷桓", "申真谞", "柯洁", "古力", "时越", "芈昱廷", "陈耀烨",
           "范廷钰", "唐韦星", "辜梓豪", "杨鼎新", "丁浩", "连笑", "常昊"]

TAGS = {
    "厚势": ["厚势", "模样", "宇宙流", "外势", "势力", "中腹", "大模样", "厚味"],
    "实地": ["实地", "捞地", "取地", "实地流", "地"],
    "战斗": ["战斗", "力战", "厮杀", "好战", "缠斗", "杀棋", "激烈", "搏杀", "攻击"],
    "轻灵": ["轻灵", "飘逸", "灵动", "弃子", "腾挪", "灵活", "柔"],
    "稳健": ["稳健", "均衡", "厚实", "本格", "官子", "细腻", "冷静", "平稳", "全面"],
    "治孤": ["治孤", "孤棋", "做活", "腾挪治孤"],
}


def fetch(q):
    url = "https://www.so.com/s?q=" + urllib.parse.quote(q)
    path = os.path.join(WEB, "last.html")
    subprocess.run(["curl", "-sL", "-m", "15", "-A", UA, "-o", path, url], check=False)
    try:
        return open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return ""


def clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def snippets(html):
    out = []
    for b in re.findall(r'<li class="res-list"(.*?)</li>', html, re.S):
        t = clean(b)
        if t:
            out.append(t[:300])
    return out


def main():
    os.makedirs(WEB, exist_ok=True)
    res = {}
    for name in PLAYERS:
        html = fetch(f"{name} 棋风 特点")
        sn = snippets(html)
        joined = " ".join(sn)
        hits = {tag: sum(joined.count(w) for w in words) for tag, words in TAGS.items()}
        res[name] = dict(n=len(sn), hits=hits, snippets=sn[:8])
        top = sorted(hits.items(), key=lambda kv: -kv[1])[:3]
        print(f"{name:<6} snips {len(sn):>2}  " + "  ".join(f"{k}{v}" for k, v in top), flush=True)
        time.sleep(1.2)
    json.dump(res, open(os.path.join(WORK, "web_style.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("saved", len(res))


if __name__ == "__main__":
    main()
