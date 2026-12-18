"""ID 映射与虚拟 ID 测试。"""
import pytest

from app.bridge.mapping import GROUP_VIRTUAL_START, MSG_ID_START, USER_VIRTUAL_START, MappingService


def test_virtual_ids_stable_and_sequential(config):
    m = MappingService(config)
    g1 = m.ensure_group("G1", official_name="群一")
    g2 = m.ensure_group("G2")
    assert g1["virtual_id"] == GROUP_VIRTUAL_START
    assert g2["virtual_id"] == GROUP_VIRTUAL_START + 1
    # 重复 ensure 不改变虚拟 ID
    g1b = m.ensure_group("G1", member_count=10)
    assert g1b["virtual_id"] == g1["virtual_id"]
    assert g1b["status"] == "virtual"
    assert m.display_group_id(g1b) == g1["virtual_id"]

    u1 = m.ensure_user("U1", openid_type="member_openid", nickname="张三")
    u2 = m.ensure_user("U2", openid_type="user_openid")
    assert u1["virtual_id"] == USER_VIRTUAL_START
    assert u2["virtual_id"] == USER_VIRTUAL_START + 1
    u1b = m.ensure_user("U1", nickname="张三丰", card="三哥", role="admin")
    assert u1b["virtual_id"] == u1["virtual_id"]
    assert u1b["nickname"] == "张三丰" and u1b["card"] == "三哥" and u1b["role"] == "admin"


def test_bind_group_real_id_and_virtual_alias(config):
    m = MappingService(config)
    g = m.ensure_group("G_OPENID")
    vid = g["virtual_id"]
    bound = m.bind_group("G_OPENID", 100200300, source="manual")
    assert bound["status"] == "confirmed" and bound["group_id"] == 100200300
    assert bound["virtual_id"] == vid  # 虚拟 ID 保留为别名
    assert m.display_group_id(bound) == 100200300
    # 按真实群号与虚拟 ID 都能反查到同一个 openid
    assert m.resolve_group(100200300)["group_openid"] == "G_OPENID"
    assert m.resolve_group(vid)["group_openid"] == "G_OPENID"
    # 解绑后回到虚拟 ID，且虚拟 ID 不变
    un = m.unbind_group("G_OPENID")
    assert un["status"] == "virtual" and un["group_id"] is None and un["virtual_id"] == vid
    assert m.display_group_id(un) == vid
    assert m.resolve_group(100200300) is None
    assert m.resolve_group(vid)["group_openid"] == "G_OPENID"


def test_bind_user_and_lookup(config):
    m = MappingService(config)
    u = m.ensure_user("MEMBER_A", openid_type="member_openid", group_openid="G1", nickname="张三", card="三哥", role="admin")
    vid = u["virtual_id"]
    bound = m.bind_user("MEMBER_A", 10002, source="token", nickname="张三", card="三哥", role="admin")
    assert bound["status"] == "confirmed" and bound["qq_id"] == 10002
    assert m.display_user_id(bound) == 10002
    assert m.resolve_user(10002)["openid"] == "MEMBER_A"
    assert m.resolve_user(vid)["openid"] == "MEMBER_A"
    # 优先返回 user_openid 类型的映射
    m.ensure_user("C2C_B", openid_type="user_openid")
    m.bind_user("C2C_B", 10002, source="manual")
    pref = m.resolve_user(10002)
    assert pref["openid"] == "C2C_B" and pref["openid_type"] == "user_openid"
    # 群内查找优先匹配该群出现过的 openid
    found = m.user_openid_for_qq_in_group(10002, "G1")
    assert found["openid"] == "MEMBER_A"
    # 解绑
    un = m.unbind_user("C2C_B")
    assert un["status"] == "virtual" and un["virtual_id"] == pref["virtual_id"]


def test_candidate_confirm_and_reject(config):
    m = MappingService(config)
    g = m.ensure_group("G_CAND")
    prop = m.propose_group("G_CAND", 555000, 0.86, auto_confirm=False, detail={"name": 0.9})
    assert prop["status"] == "candidate" and prop["group_id"] == 555000
    # candidate 状态下展示 ID 仍为虚拟 ID
    assert m.display_group_id(prop) == g["virtual_id"]
    # 不会覆盖已 confirmed
    m.bind_group("G_CAND", 555000, source="manual")
    assert m.propose_group("G_CAND", 666000, 0.99) is None
    # 拒绝候选
    m2 = MappingService(config)
    g2 = m2.ensure_group("G_REJ")
    m2.propose_group("G_REJ", 777000, 0.8)
    rej = m2.reject_candidate("group", g2["id"])
    assert rej["status"] == "virtual" and rej["group_id"] is None
    assert 777000 in (rej["meta"].get("rejected_candidates") or [])

    u = m2.ensure_user("U_CAND")
    m2.propose_user("U_CAND", 10086, 0.85)
    cands = m2.list_candidates("user")
    assert any(c["openid"] == "U_CAND" for c in cands)
    conf = m2.confirm_candidate("user", u["id"])
    assert conf["status"] == "confirmed" and conf["qq_id"] == 10086


def test_propose_group_blocks_duplicate_real_id(config):
    m = MappingService(config)
    m.bind_group("G_A", 123456, source="manual")
    m.ensure_group("G_B")
    assert m.propose_group("G_B", 123456, 0.95) is None
    assert m.get_group("G_B")["status"] == "virtual"


def test_message_id_mapping_and_ranges(config):
    m = MappingService(config)
    mid1 = m.alloc_message_id(official_msg_id="ROBOT1.0_abc", payload={"post_type": "message", "message_id": 0}, source="official")
    mid2 = m.alloc_message_id(official_msg_id="ROBOT1.0_def", payload={}, source="official")
    assert mid1 >= MSG_ID_START and mid1 < 2000000000
    assert mid2 == mid1 + 1
    # 幂等：同一官方 msg_id 返回同一数字 ID
    assert m.alloc_message_id(official_msg_id="ROBOT1.0_abc", payload={}) == mid1
    m.set_message_payload(mid1, {"message_id": mid1, "message": [{"type": "text", "data": {"text": "hi"}}]})
    assert m.get_message_payload(mid1)["message_id"] == mid1
    assert m.official_id_for(mid1) == "ROBOT1.0_abc"
    assert m.onebot_id_for_official("ROBOT1.0_abc") == mid1
    assert m.get_message_payload(999) is None


# ------------------------------------------------------------------ 真实 10 位 QQ / 虚拟号段（v1.0.4）
def test_real_qq_over_two_billion_can_bind(config):
    m = MappingService(config)
    u = m.ensure_user("OPENID_REAL")
    vid = u["virtual_id"]
    assert vid >= USER_VIRTUAL_START >= 21000000000  # 新虚拟号段为 11 位，避开 10 位真实 QQ
    # 2345678901 这样的 10 位真实 QQ 号（> 2^31）必须可以绑定
    bound = m.bind_user("OPENID_REAL", 2345678901, source="manual")
    assert bound["status"] == "confirmed" and bound["qq_id"] == 2345678901
    assert m.display_user_id(bound) == 2345678901
    assert bound["virtual_id"] == vid  # 虚拟别名保留
    # 按真实 QQ 与虚拟别名都能反查到同一个 openid
    assert m.resolve_user(2345678901)["openid"] == "OPENID_REAL"
    assert m.resolve_user(vid)["openid"] == "OPENID_REAL"
    # 后续新用户继续从 11 位新号段递增
    u2 = m.ensure_user("OPENID_2")
    assert u2["virtual_id"] >= 21000000000 and u2["virtual_id"] > vid


def test_group_virtual_range_and_ten_digit_real_group(config):
    m = MappingService(config)
    g = m.ensure_group("G_NEW")
    assert g["virtual_id"] >= GROUP_VIRTUAL_START >= 20000000000
    b = m.bind_group("G_NEW", 123456789, source="manual")
    assert b["status"] == "confirmed" and b["group_id"] == 123456789
    assert m.resolve_group(123456789)["group_openid"] == "G_NEW"
    assert m.resolve_group(g["virtual_id"])["group_openid"] == "G_NEW"


def test_bind_rejects_conflict_with_another_users_virtual_id(config):
    m = MappingService(config)
    a = m.ensure_user("USER_A")
    b = m.ensure_user("USER_B")
    with pytest.raises(ValueError) as ei:
        m.bind_user("USER_B", a["virtual_id"], source="manual")
    assert "虚拟 ID" in str(ei.value)
    # 用户绑定恰好等于自己虚拟别名的真实号不冲突
    ok = m.bind_user("USER_A", a["virtual_id"], source="manual")
    assert ok["status"] == "confirmed" and ok["qq_id"] == a["virtual_id"]


def test_legacy_virtual_ids_still_resolvable_and_new_alloc_uses_new_range(config):
    from app.bridge.mapping import LEGACY_GROUP_VIRTUAL_START, LEGACY_USER_VIRTUAL_START
    from app.db import db_session
    from app.models import GroupMap, UserMap, VirtualId

    m = MappingService(config)
    legacy_uid = LEGACY_USER_VIRTUAL_START + 3
    legacy_gid = LEGACY_GROUP_VIRTUAL_START + 7
    with db_session() as s:
        s.add(VirtualId(kind="user", ref_openid="LEGACY_U", virtual_id=legacy_uid))
        s.add(UserMap(openid="LEGACY_U", virtual_id=legacy_uid, status="virtual", meta={}))
        s.add(VirtualId(kind="group", ref_openid="LEGACY_G", virtual_id=legacy_gid))
        s.add(GroupMap(group_openid="LEGACY_G", virtual_id=legacy_gid, status="virtual", meta={}))
    # 旧号段虚拟 ID 继续可解析（别名兼容，避免下游会话分裂）
    assert m.resolve_user(legacy_uid)["openid"] == "LEGACY_U"
    assert m.resolve_group(legacy_gid)["group_openid"] == "LEGACY_G"
    # 新分配使用 11 位新号段
    assert m.ensure_user("NEW_U")["virtual_id"] >= 21000000000
    assert m.ensure_group("NEW_G")["virtual_id"] >= 20000000000
