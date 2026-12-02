"""피플그룹 기관들의 유튜브 새 영상을 news.json에 자동으로 추가합니다.

- 아래 CHANNELS에 적힌 채널의 유튜브 목록(채널마다 최근 영상 약 15개)을 읽어,
  news.json에 없는 영상만 추가합니다.
- rejected.json에 있는 주소(내려 달라고 한 소식)는 다시 추가하지 않습니다.
- 기존 항목은 절대 지우거나 바꾸지 않습니다.
- 채널 하나가 안 열려도 나머지 채널은 그대로 처리합니다.

채널을 더 넣고 싶으면 CHANNELS에 한 줄을 추가하면 됩니다.
  (채널 ID, 기관 키, 제목 앞에 붙일 말머리, 출처 이름)
기관 키: foundation 재단법인 피플 · sanjae 노무법인 산재 · somang 노무법인 소망
        taeyang 노무법인 태양 · road 노무법인 길 · gangbuk 강북노동자복지관
        peoplencom 피플앤컴 · dream 피플앤드림 · medi 피플메디
"""
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

CHANNELS = [
    ("UCEAErnUNunr3EjphGoA4eEg", "sanjae", "[산재TV]", "산재TV 노무법인산재 (유튜브)"),
    ("UCh6o3l3JgYMqbvp1THo2W6Q", "taeyang", "[산재의 태양]", "산재의 태양 노무법인 태양 (유튜브)"),
    ("UC93w4jTsmAMh0KrjYFnK6SA", "foundation", "[미래일터안전보건포럼]", "미래일터안전보건포럼 (유튜브)"),
    ("UCqL44OjUD5kdztKwVyIXnaw", "foundation", "[피플방송]", "피플방송 재단법인 피플 (유튜브)"),
]
VIDEO_TYPE = "영상"

ROOT = Path(__file__).resolve().parent.parent
NEWS = ROOT / "news.json"
REJECTED = ROOT / "rejected.json"
KST = timezone(timedelta(hours=9))
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def video_id_of(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def fetch_feed(channel_id):
    """유튜브 목록 주소가 가끔 일시적으로 404를 내므로, 주소 두 개를 번갈아 몇 번 시도합니다."""
    feeds = [
        f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}",
        f"https://www.youtube.com/feeds/videos.xml?playlist_id=UU{channel_id[2:]}",
    ]
    last = None
    for _ in range(3):
        for url in feeds:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (peoplegroup-news feed reader)"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read()
            except Exception as e:  # noqa: BLE001
                last = e
                print("목록 읽기 실패:", url, e)
        time.sleep(10)
    print("이 채널 목록을 이번에는 못 읽었어요. 다음 실행 때 다시 시도합니다:", channel_id, last)
    return None


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        title = (e.findtext("a:title", namespaces=NS) or "").strip()
        published = e.findtext("a:published", namespaces=NS) or ""
        if not vid or not title:
            continue
        date = ""
        try:
            date = datetime.fromisoformat(published.replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%d")
        except ValueError:
            pass
        out.append({"vid": vid, "title": title, "date": date})
    return out


def main():
    data = json.loads(NEWS.read_text(encoding="utf-8"))
    items = data["items"]

    known = {video_id_of(i.get("url")) for i in items} - {None}
    known |= {i.get("id", "")[3:] for i in items if i.get("id", "").startswith("yt-")}
    if REJECTED.exists():
        for r in json.loads(REJECTED.read_text(encoding="utf-8")):
            v = video_id_of(r if isinstance(r, str) else (r or {}).get("url"))
            if v:
                known.add(v)

    added = []
    for channel_id, org, prefix, source in CHANNELS:
        xml_bytes = fetch_feed(channel_id)
        if not xml_bytes:
            continue
        try:
            videos = parse(xml_bytes)
        except ET.ParseError as e:
            print("목록 해석 실패:", channel_id, e)
            continue
        for v in videos:
            if v["vid"] in known:
                continue
            title = v["title"] if v["title"].startswith(prefix) else f"{prefix} {v['title']}"
            added.append({
                "id": f"yt-{v['vid']}",
                "date": v["date"],
                "org": org,
                "type": VIDEO_TYPE,
                "title": title,
                "summary": "",
                "url": f"https://www.youtube.com/watch?v={v['vid']}",
                "source": source,
            })
            known.add(v["vid"])

    if not added:
        print("새 영상 없음")
        return

    items.extend(added)
    # 날짜 최신순(날짜 없는 항목은 맨 뒤), 같은 날짜는 기존 순서 유지
    dated = sorted([i for i in items if i.get("date")], key=lambda i: i["date"], reverse=True)
    undated = [i for i in items if not i.get("date")]
    data["items"] = dated + undated
    data["updated"] = datetime.now(KST).strftime("%Y-%m-%d")
    NEWS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for a in added:
        print("추가:", a["date"], a["title"], a["url"])


if __name__ == "__main__":
    main()
