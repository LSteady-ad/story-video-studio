# -*- coding: utf-8 -*-
"""镜头首帧来源的统一判定。

规则（范围从大到小）：
  1. segment（大段/场景）是最高优先级边界：一个 segment 的第一镜永远用
     文生图新首帧，绝不接上一段的尾帧——因为大分段之间是场景/时间/地点
     切换，硬把上个场景的尾帧接过来会造成画面错乱。
  2. 段内非首镜：只有标了 frame_source == "reuse_prev" 才接力尾帧；
     没有标则各自独立生成新首帧。
  3. 兜底：没有 segment 字段的旧分镜表按"整片一个段"处理，行为与改造前一致。

AI 写 storyboard.json 时只需给每镜标 segment（同一连续场景用同一个值），
再给需要连贯动作的段内镜标 frame_source: reuse_prev。脚本会自动在段首断开。
"""
REUSE = 'reuse_prev'


def _seg(shot):
    v = shot.get('segment')
    return v if v not in (None, '') else '__default__'


def is_segment_start(shots, idx):
    """该镜是不是所属 segment 的第一镜。

    只看紧邻的前一镜：与前一镜不同段（或没有前一镜）即为段首。
    不能一路往前找，否则同段第 2、3 镜会因为更早处存在别的段被误判成段首。
    """
    if idx <= 0:
        return True
    return _seg(shots[idx - 1]) != _seg(shots[idx])


def use_reuse_prev(shots, idx):
    """该镜最终是否使用'上一镜尾帧'当首帧。

    段首永远 False；段内仅当 frame_source=reuse_prev 才 True。
    """
    if idx <= 0:
        return False
    if is_segment_start(shots, idx):
        return False
    return shots[idx].get('frame_source') == REUSE
