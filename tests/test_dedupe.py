"""去重指纹、去重引擎与回环防护测试。"""
import asyncio
import time

import pytest

from app.bridge.dedupe import DedupeEngine, EchoGuard, make_fingerprint
from app.onebot.segments import official_fingerprint_text, segments_fingerprint_text, parse_cq_string


def test_fingerprint_matches_both_sides():
    official_text = official_fingerprint_text("<@all> 大家好 我是张三 <@u1>", [])
    onebot_text = segments_fingerprint_text(parse_cq_string("[CQ:at,qq=all] 大家好 我是张三 [CQ:at,qq=10002]"))
    assert official_text == onebot_text == "大家好 我是张三"
    fp1 = make_fingerprint("GROUP_OPENID", "MEMBER_OPENID", official_text)
    fp2 = make_fingerprint("GROUP_OPENID", "MEMBER_OPENID", onebot_text)
    assert fp1 == fp2
    assert make_fingerprint("G", "U", "a") != make_fingerprint("G", "U", "b")


@pytest.mark.asyncio
async def test_dedupe_first_arrival_drops_second():
    engine = DedupeEngine()
    pushed = []

    async def push():
        pushed.append(1)

    r1 = await engine.submit("fp1", "official", 1.0, "first_arrival", push)
    r2 = await engine.submit("fp1", "onebot", 1.0, "first_arrival", push)
    assert r1 == "pushed"
    assert r2 == "dedup"
    assert len(pushed) == 1
    assert engine.entries["fp1"].dropped == 1


@pytest.mark.asyncio
async def test_dedupe_window_expires():
    engine = DedupeEngine()
    pushed = []

    async def push():
        pushed.append(1)

    await engine.submit("fp2", "official", 0.05, "first_arrival", push)
    await asyncio.sleep(0.08)
    r = await engine.submit("fp2", "onebot", 0.05, "first_arrival", push)
    assert r == "pushed"
    assert len(pushed) == 2


@pytest.mark.asyncio
async def test_dedupe_prefer_onebot_waits_for_preferred():
    engine = DedupeEngine()
    pushed = []

    async def push_onebot():
        pushed.append("onebot")

    # 官方先到（非优先）：进入等待窗口
    r1 = await engine.submit("fp3", "official", 0.3, "prefer_onebot", push_onebot)
    assert r1 == "held"
    assert pushed == []

    async def push_pref():
        pushed.append("onebot")

    r2 = await engine.submit("fp3", "onebot", 0.3, "prefer_onebot", push_pref)
    assert r2 == "pushed_preferred"
    assert pushed == ["onebot"]
    await asyncio.sleep(0.35)
    assert pushed == ["onebot"]  # 延迟推送被取消，没有重复


@pytest.mark.asyncio
async def test_dedupe_prefer_official_delayed_push_when_preferred_missing():
    engine = DedupeEngine()
    pushed = []

    async def push():
        pushed.append("onebot")

    r1 = await engine.submit("fp4", "onebot", 0.1, "prefer_official", push)
    assert r1 == "held"
    await asyncio.sleep(0.2)
    assert pushed == ["onebot"]
    # 窗口已过，同样内容视为新消息（重新进入等待窗口）
    r2 = await engine.submit("fp4", "onebot", 0.1, "prefer_official", push)
    assert r2 == "held"
    await asyncio.sleep(0.2)
    assert pushed == ["onebot", "onebot"]


def test_echo_guard():
    guard = EchoGuard()
    guard.record(["g1", "100200300"], "你好 世界", window=5)
    assert guard.hit(["g1"], "你好 世界") is True
    assert guard.hit(["100200300"], "  你好   世界 ") is True
    assert guard.hit(["g2"], "你好 世界") is False
    assert guard.hit(["g1"], "别的内容") is False
    guard.record(["short"], "abc", window=0.05)
    time.sleep(0.08)
    assert guard.hit(["short"], "abc") is False
    # window <= 0 不记录
    guard.record(["none"], "xyz", window=0)
    assert guard.hit(["none"], "xyz") is False
