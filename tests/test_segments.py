"""消息段 / CQ 码 / 官方 content 转换测试。"""
from app.onebot.segments import (
    cq_escape,
    cq_unescape,
    official_content_to_segments,
    official_fingerprint_text,
    official_plain_text,
    parse_cq_string,
    segments_fingerprint_text,
    segments_to_cq,
    segments_to_official_content,
    segments_to_text,
)


def test_cq_string_roundtrip():
    msg = "你好[CQ:at,qq=10002] 看[CQ:image,file=abc.jpg,url=http://x/y.jpg] [CQ:face,id=14][CQ:record,file=r.amr][CQ:video,file=v.mp4][CQ:reply,id=99]"
    segs = parse_cq_string(msg)
    types = [s["type"] for s in segs]
    assert types == ["text", "at", "text", "image", "text", "face", "record", "video", "reply"]
    assert segs[1]["data"]["qq"] == "10002"
    assert segs[3]["data"]["url"] == "http://x/y.jpg"
    assert segs[5]["data"]["id"] == "14"
    assert segs[8]["data"]["id"] == "99"
    # 再转回 CQ 码，at 与 face 能还原
    cq = segments_to_cq(segs)
    assert "[CQ:at,qq=10002]" in cq
    assert "[CQ:face,id=14]" in cq
    assert "[CQ:image,file=abc.jpg,url=http://x/y.jpg]" in cq


def test_cq_escaping():
    text = "a&b[c],d"
    esc = cq_escape(text)
    assert esc == "a&amp;b&#91;c&#93;&#44;d"
    assert cq_unescape(esc) == text
    segs = parse_cq_string(f"[CQ:text]{esc}")
    # 纯文本带转义应还原
    segs2 = parse_cq_string("&#91;不是CQ&#93;")
    assert segs2 == [{"type": "text", "data": {"text": "[不是CQ]"}}]


def test_segments_to_text_and_fingerprint():
    segs = [
        {"type": "at", "data": {"qq": "10002"}},
        {"type": "text", "data": {"text": "  你好  "}},
        {"type": "image", "data": {"file": "a.jpg"}},
    ]
    assert segments_to_text(segs) == "@10002  你好  [图片]"
    assert "10002" not in segments_to_text(segs, include_at=False)
    # 指纹忽略 at，压缩空白并小写
    assert segments_fingerprint_text(segs) == "你好 [图片]"
    assert segments_fingerprint_text([{"type": "at", "data": {"qq": "all"}}, {"type": "text", "data": {"text": " 你好 [图片] "}}]) == "你好 [图片]"


def test_official_content_to_segments():
    content = "<@ALL> <@member_openid_abc> 你好 <@xyz>"
    calls = []

    def resolver(openid):
        calls.append(openid)
        return {"member_openid_abc": "10002", "xyz": "2100000001"}.get(openid, openid)

    segs, warnings = official_content_to_segments(content, resolver, attachments=[])
    types = [s["type"] for s in segs]
    assert types == ["at", "text", "at", "text", "at"]
    assert segs[0]["data"]["qq"] == "all"
    assert segs[2]["data"]["qq"] == "10002"
    assert segs[4]["data"]["qq"] == "2100000001"
    assert segs[1]["data"]["text"] == " "
    assert warnings == []


def test_official_content_attachments():
    content = "看这个 <@u1>"
    attachments = [
        {"content_type": "image/jpeg", "url": "https://example.com/a.jpg", "filename": "a.jpg", "size": 123, "width": 10, "height": 20},
        {"content_type": "voice/silk", "url": "https://example.com/a.silk"},
        {"content_type": "video/mp4", "url": "https://example.com/a.mp4"},
        {"content_type": "file", "url": "https://example.com/f.pdf", "filename": "f.pdf"},
    ]
    segs, _ = official_content_to_segments(content, lambda o: "10002", attachments)
    types = [s["type"] for s in segs]
    assert types == ["text", "at", "image", "record", "video", "file"]
    assert segs[2]["data"]["url"] == "https://example.com/a.jpg"
    assert segs[2]["data"]["file"] == "a.jpg"
    assert segs[-1]["data"]["name"] == "f.pdf"


def test_official_plain_text_and_fingerprint():
    assert official_plain_text("<@all> 你好 <@abc>", [{"content_type": "image/png"}]) == "你好 [图片]"
    assert official_fingerprint_text("<@all> 你好 <@abc>", [{"content_type": "image/png"}]) == "你好 [图片]"
    # 与 OneBot 侧带 at 的消息指纹一致
    onebot_segs = parse_cq_string("[CQ:at,qq=all] 你好 [CQ:at,qq=10002][CQ:image,file=x.png]")
    assert segments_fingerprint_text(onebot_segs) == "你好 [图片]"


def test_segments_to_official_content():
    segs = [
        {"type": "at", "data": {"qq": "all"}},
        {"type": "text", "data": {"text": " 你好 "}},
        {"type": "at", "data": {"qq": "10002"}},
        {"type": "at", "data": {"qq": "10003"}},
        {"type": "reply", "data": {"id": "1"}},
    ]
    out = segments_to_official_content(segs, lambda qq: "openid_10002" if qq == "10002" else "")
    assert out == "<qqbot-at-everyone /> 你好 <@openid_10002>@10003"
