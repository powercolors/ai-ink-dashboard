#!/usr/bin/env python3
"""Create self-contained promotional SVGs from fictional data only; never query a user account."""
from html import escape
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagram/ai-ink-dashboard'
FONT = 'PingFang SC,Noto Sans SC,Microsoft YaHei,sans-serif'


def rect(x, y, w, h, fill, radius=0, stroke='none', sw=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def text(x, y, value, size=24, color='#111111', weight=400, anchor='start'):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>'


def line(x1, y1, x2, y2, color='#111111', sw=2):
    return f'<path d="M{x1} {y1}H{x2}" stroke="{color}" stroke-width="{sw}"/>' if y1 == y2 else \
           f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{color}" stroke-width="{sw}"/>'


def task(x, y, number, status, active=False):
    fill, ink = ('#111111', '#ffffff') if active else ('#ffffff', '#111111')
    return (rect(x, y, 550, 72, fill) + line(x, y, x + 550, y, ink if active else '#b4b4b4', 1) +
            text(x + 14, y + 29, f'任务 {number}', 25, ink, 600 if active else 400) +
            text(x + 14, y + 59, status, 20, ink))


def screen():
    """A diagram of the native landscape UI, matching its controls and information hierarchy."""
    parts = [rect(0, 0, 1200, 850, '#ffffff')]
    labels = ['↶', '↷', '▯', 'A+', 'A−', '⚙']
    for index, label in enumerate(labels):
        x = 18 + index * 91
        parts += [rect(x, 12, 76, 62, '#ffffff', 0, '#111111', 2),
                  text(x + 38, 55, label, 31, anchor='middle')]
    parts += [text(616, 53, '12:30', 26, weight=600), rect(1110, 12, 70, 62, '#ffffff', 0, '#111111', 2),
              text(1145, 55, '×', 38, anchor='middle'),
              rect(18, 92, 1162, 48, '#ffffff', 0, '#111111', 2),
              text(32, 124, '示例更新：任务 2 已完成 · 额度与重置卡已同步', 23, weight=600),
              text(22, 187, 'CODEX  68%', 32, weight=700),
              text(22, 219, '进行中 1 · 共 3 项', 18),
              text(628, 187, 'ZCODE  42%', 32, weight=700),
              text(628, 219, '进行中 1 · 共 3 项', 18),
              line(600, 158, 600, 482, '#111111', 2)]
    for x, entries in [(22, [('运行中 · 12分', True), ('本轮完成', True), ('等待操作', False)]),
                       (628, [('运行中 · 6分', True), ('本轮完成', False), ('本轮完成', False)])]:
        for index, (status, active) in enumerate(entries):
            parts.append(task(x, 234 + index * 82, index + 1, status, active))
    parts += [line(20, 488, 1180, 488), text(22, 531, 'CODEX · 每周额度', 27, weight=600),
              rect(22, 550, 1156, 15, '#ffffff', 0, '#111111', 2), rect(24, 552, 784, 11, '#111111'),
              text(22, 642, '68%', 64, weight=700), text(388, 609, '距离恢复 2天4小时', 31, weight=600),
              text(388, 645, '恢复时间为演示值', 20), line(20, 669, 1180, 669),
              text(22, 711, 'Codex 重置卡', 26, weight=600), text(22, 769, '2 张', 47, weight=700),
              text(628, 711, 'ZCode 重置卡', 26, weight=600),
              text(628, 753, '5 小时卡 3 张', 26), text(628, 790, '每周卡 1 张', 26),
              line(600, 688, 600, 801, '#111111', 1),
              text(22, 833, '示例数据 · 不对应任何真实任务、账号或余额', 18, '#555555')]
    return ''.join(parts)


def kindle(x, y, scale=1):
    return (f'<g transform="translate({x} {y}) scale({scale})">' +
            rect(0, 0, 1320, 986, '#171b23', 55, '#353c48', 3) +
            rect(44, 43, 1232, 898, '#080b10', 22) +
            '<g transform="translate(60 66)">' + screen() + '</g>' +
            '<circle cx="1301" cy="492" r="4" fill="#4a5261"/>' + '</g>')


def svg(width, height, title, description, body, dark=False):
    defs = '''<defs>
      <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#1e293b" stroke-width="0.6"/></pattern>
      <marker id="arrow" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto"><path d="M0 0L10 4L0 8Z" fill="#34d399"/></marker>
    </defs>'''
    style = f'<style>text{{font-family:{FONT};}}path{{stroke-linecap:round;stroke-linejoin:round;}}</style>'
    background = rect(0, 0, width, height, '#0f172a' if dark else '#eef1f5')
    if dark:
        background += rect(0, 0, width, height, 'url(#grid)')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">'
            f'<title id="title">{escape(title)}</title><desc id="description">{escape(description)}</desc>' +
            defs + style + background + body + '</svg>\n')


def interface_figure():
    body = text(100, 84, 'AI INK DASHBOARD · by C.LeMay', 22, '#526174', 600)
    body += text(100, 157, '一眼看到 Agent 的进展', 52, '#152033', 700)
    body += text(100, 205, '任务状态 · 运行时长 · 剩余额度 · 重置卡余额', 26, '#526174')
    body += kindle(140, 260)
    body += rect(145, 267, 1310, 972, 'none', 50, '#5e8195', 4)
    body += text(105, 1320, '① 灯光闪烁：任务变化时抬眼就能发现', 26, '#273d50', 600)
    body += text(105, 1370, '② 局部反白闪动：只突出发生变化的区域', 26, '#273d50', 600)
    body += text(105, 1415, '图中任务 2 展示完成后的反白提示；实际为短时闪动，可配置或关闭。', 20, '#526174')
    body += text(800, 1490, 'Kindle 本机界面示意 · 全部任务与数字均为虚构示例', 23, '#526174', anchor='middle')
    return svg(1600, 1540, 'Kindle 任务与额度界面示意',
               '虚构界面：Codex 和 ZCode 任务、运行时长、周额度及重置卡，不含任何真实账号信息。', body)


def laptop():
    body = rect(84, 322, 536, 344, '#080d17', 20, '#475569', 3)
    body += rect(104, 346, 496, 294, '#152238', 8)
    body += text(128, 382, 'Mac · AGENTS', 20, '#e2e8f0', 600)
    body += rect(126, 406, 452, 90, '#0f172a', 10, '#1f806c')
    body += text(145, 439, 'CODEX', 20, '#34d399', 600)
    body += text(145, 475, '运行中 1  ·  等待 1', 23, '#f8fafc')
    body += rect(126, 516, 452, 90, '#0f172a', 10, '#65518f')
    body += text(145, 549, 'ZCODE', 20, '#a78bfa', 600)
    body += text(145, 585, '运行中 1  ·  本轮完成 2', 23, '#f8fafc')
    body += '<path d="M60 669H644L674 699Q674 713 651 713H52Q30 713 30 699Z" fill="#475569" stroke="#64748b" stroke-width="2"/>'
    body += '<path d="M279 669H422L407 683H294Z" fill="#1e293b"/>'
    return body


def linkage_figure():
    body = text(80, 66, 'AI INK DASHBOARD  /  MAC × KINDLE · by C.LeMay', 20, '#94a3b8', 600)
    body += text(80, 142, '让闲置 Kindle，成为 Agent 状态屏', 49, '#f8fafc', 700)
    body += text(80, 193, '任务在 Mac 上运行，进展在墨水屏上持续可见。', 26, '#cbd5e1')
    # Network region and connectors are drawn before opaque device/service boxes.
    body += rect(672, 315, 242, 365, 'none', 20, '#334155', 2)
    body += text(793, 353, '同一可信局域网', 20, '#94a3b8', 600, 'middle')
    body += '<path d="M625 507H704" fill="none" stroke="#34d399" stroke-width="3" marker-end="url(#arrow)"/>'
    body += '<path d="M876 507H934" fill="none" stroke="#34d399" stroke-width="3" marker-end="url(#arrow)"/>'
    body += rect(706, 432, 170, 150, '#0f172a', 14)
    body += rect(706, 432, 170, 150, '#12372f', 14, '#34d399', 2)
    body += text(791, 475, 'Mac 服务端', 22, '#e2e8f0', 600, 'middle')
    body += text(791, 515, '只读汇总状态', 18, '#a7f3d0', anchor='middle')
    body += text(791, 549, '变化时主动通知', 18, '#a7f3d0', anchor='middle')
    body += text(793, 619, '先刷新内容', 19, '#94a3b8', anchor='middle')
    body += text(793, 651, '再闪光、反白提醒', 18, '#e2e8f0', anchor='middle')
    body += laptop()
    body += kindle(938, 296, 0.445)
    body += text(104, 771, 'Mac：继续运行 agent', 27, '#f8fafc', 600)
    body += text(104, 812, '账户凭据留在 Mac', 20, '#94a3b8')
    body += text(960, 787, 'Kindle：抬眼查看进展', 27, '#f8fafc', 600)
    body += text(960, 828, '前光闪烁 + 变化区域反白闪动', 20, '#cbd5e1')
    for index, (label, color) in enumerate([('任务状态', '#22d3ee'), ('运行时长', '#34d399'),
                                          ('剩余额度', '#a78bfa'), ('重置卡余额', '#fbbf24')]):
        x = 82 + index * 365
        body += rect(x, 877, 340, 68, '#152238', 14, '#334155')
        body += '<circle cx="' + str(x + 30) + '" cy="911" r="5" fill="' + color + '"/>'
        body += text(x + 53, 920, label, 24, '#e2e8f0', 500)
    body += text(80, 998, '图示与数字均为示例。需 Mac 服务在线、Kindle 已越狱、局域网可互访。', 19, '#94a3b8')
    body += text(80, 1036, 'github.com/powercolors/ai-ink-dashboard', 19, '#cbd5e1')
    return svg(1600, 1080, 'Mac 与 Kindle 联动推广示意',
               'Mac 上的 Codex 和 ZCode 由本机服务只读汇总，经可信局域网通知 Kindle 显示任务、额度和重置卡。全部数字虚构。', body, True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in [('kindle-interface.svg', interface_figure()), ('mac-kindle-link.svg', linkage_figure())]:
        ET.fromstring(content)
        path = OUT / name
        path.write_text(content, encoding='utf-8')
        print(path.relative_to(ROOT))


if __name__ == '__main__':
    main()
