"""把小程序的 WXSS 1:1 转成网页 CSS。

rpx 与 vw 的换算：750rpx = 100vw  =>  1rpx = 100/750 vw
（小程序 rpx 本身就是按屏幕宽度线性缩放，vw 是它的精确等价物，保真度最高）
页面级 WXSS 统一加作用域前缀，避免同名类（.ct-icon / .kv / .op ...）跨页互相污染。
"""
import os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MP = os.path.normpath(os.path.join(ROOT, "..", "litedock-miniprogram"))
OUT = os.path.join(ROOT, "www", "css", "litedock.css")

GLOBAL = "app.wxss"
PAGES = [
    ("index", "pages/index/index.wxss"),
    ("detail", "pages/detail/detail.wxss"),
    ("settings", "pages/settings/settings.wxss"),
    ("connect", "pages/connect/connect.wxss"),
    ("about", "pages/about/about.wxss"),
]

COMMENT = re.compile(r"/\*.*?\*/", re.S)
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.S)
# 负向后视排除字母/数字/下划线/点；但需单独允许 ".5rpx" 这类省略前导 0 的写法。
# 旧版 (?![\w.]) 会把 ".5rpx" 的点拦住导致 0.5rpx 漏转（app.wxss .title letter-spacing）。
RPX = re.compile(r"(?<![A-Za-z0-9_])(-?\d+(?:\.\d+)?|\.\d+)rpx\b")


def convert_unit(css):
    def sub(m):
        val = float(m.group(1))
        if abs(val) <= 1.0:          # 1rpx 边框在 WebView 里太细，保底 1px
            return "1px" if val > 0 else "-1px"
        return ("%.4f" % (val / 7.5)).rstrip("0").rstrip(".") + "vw"
    return RPX.sub(sub, css)


def scope(css, prefix):
    """给每条规则的选择器加作用域前缀（跳过 @规则 / 注释）。"""
    def rule_sub(m):
        sels, body = m.group(1), m.group(2)
        sels = sels.strip()
        if not sels or sels.startswith("@"):
            return m.group(0)
        parts = []
        for s in sels.split(","):
            s = s.strip()
            if not s:
                continue
            if s == "page":
                parts.append(prefix + " .page")   # 页面根容器
                continue
            parts.append(prefix + " " + s)
        return ", ".join(parts) + " {" + body + "}"

    return RULE.sub(rule_sub, css)


# ============================================================================
# APP 1.0.33 外观主题：语义变量化后处理
# ----------------------------------------------------------------------------
# 小程序 WXSS 不支持 CSS 变量（小程序端不消费 var()），所以变量化只发生在
# APP 构建产物 litedock.css 里，小程序源码保持零改动。
# 规则：把硬编码色换成 var(--语义变量, 原值)。
#   · 带 fallback 的写法保证「自定义模式」（从未写过变量）下像素级不变；
#   · 主题模式只要改 :root 上的变量值，就能整屏换肤，不必重排 DOM。
# 变量名与 Web 端 app.css 的 37 个语义变量一一对应（同源同义）。
# ============================================================================

# 逐条声明：选择器后缀 + 属性 + 变量名
_VAR_TABLE = [
    (".ld-root", "background", "page-bg"), (".ld-root", "color", "ink"),
    ("button", "color", "ink"),
    (".card", "background", "surface"), (".card", "box-shadow", "card-shadow"),
    (".subtitle", "color", "ink-2"), (".section-title", "color", "ink"),
    (".muted", "color", "ink-2"), (".tiny", "color", "ink-3"),
    (".btn", "background", "surface-2"), (".btn", "color", "ink-2"),
    (".btn-primary", "background", "accent"), (".btn-primary", "color", "on-accent"),
    (".btn-ghost", "background", "surface"), (".btn-ghost", "border", "card-border"),
    (".btn-ghost", "color", "ink-2"),
    (".btn-danger", "background", "st-stop-bg"), (".btn-danger", "color", "st-stop-ink"),
    (".chip", "background", "surface-2"), (".chip", "color", "ink-2"),
    (".divider", "background", "line-2"),
    (".state-card", "background", "surface"), (".state-card", "box-shadow", "card-shadow"),
    (".state-icon", "color", "ink-3"), (".state-desc", "color", "ink-2"),
    (".field-label", "color", "ink-2"),
    (".field-input", "background", "surface-2"), (".field-input", "border", "line-2"),
    (".field-input", "color", "ink"),
    (".field-hint", "color", "ink-3"),
    (".notice", "background", "accent-soft"), (".notice", "color", "ink-2"),
    (".notice-warn", "background", "warn-bg"), (".notice-warn", "color", "warn"),
    (".hero", "border", "card-border"), (".hero", "box-shadow", "card-shadow"),
    (".hero-title", "color", "ink"), (".hero-sub", "color", "ink-2"),
    (".conn-badge", "background", "glass-strong"), (".conn-badge", "border", "card-border"),
    (".conn-badge", "color", "ink-2"),
    (".stat", "background", "glass"), (".stat", "border", "card-border"),
    (".stat", "box-shadow", "card-shadow"),
    (".stat-label", "color", "ink-2"),
    (".s-green", "background", "st-run"), (".s-indigo", "background", "accent"),
    (".s-teal", "background", "accent-2"), (".s-slate", "background", "st-stop"),
    (".s-orange", "background", "st-pause"),
    (".stat-num", "color", "ink"),
    (".search-bar", "background", "glass-strong"), (".search-bar", "box-shadow", "card-shadow"),
    (".search-icon", "color", "ink-3"), (".search-input", "color", "ink"),
    (".search-ph", "color", "ink-3"), (".search-clear", "color", "ink-3"),
    (".welcome", "background", "surface"), (".welcome", "box-shadow", "card-shadow"),
    (".welcome-title", "color", "ink"), (".welcome-desc", "color", "ink-2"),
    (".welcome-eg", "background", "surface-2"),
    (".welcome-eg-k", "color", "ink-2"), (".welcome-eg-v", "color", "accent-ink"),
    (".group-title", "color", "ink"), (".group-sub", "color", "ink-2"),
    (".group-toggle", "background", "surface"), (".group-toggle", "border", "card-border"),
    (".group-toggle", "color", "ink-2"),
    (".group-toggle.is-on", "background", "accent-soft"),
    (".group-toggle.is-on", "border-color", "accent-line"),
    (".group-toggle.is-on", "color", "accent-ink"),
    (".group-folded", "border", "line-2"), (".group-folded", "color", "ink-3"),
    (".ct", "background", "glass"), (".ct", "box-shadow", "card-shadow"),
    (".ct-name", "color", "ink"), (".ct-image", "color", "ink-3"),
    (".ct-state", "color", "ink-2"),
    (".self-flag", "background", "accent-soft"), (".self-flag", "color", "accent-ink"),
    (".ct-status", "color", "ink-2"),
    (".ct-status.status-warn", "color", "warn"),
    (".status-warn-tag", "background", "warn-bg"), (".status-warn-tag", "color", "warn"),
    (".meter-label", "color", "ink-2"), (".meter-label .strong", "color", "ink"),
    (".bar", "background", "line-2"),
    (".ports-label", "color", "ink-2"), (".ports-label", "border-left", "accent"),
    (".port-chip", "color", "accent-ink"), (".port-chip", "background", "accent-soft"),
    (".port-chip", "border", "accent-line"),
    (".no-port", "color", "ink-2"),
    (".op", "background", "glass-strong"), (".op", "border", "card-border"),
    (".op", "color", "ink-2"), (".op", "box-shadow", "card-shadow"),
    (".op-primary", "background", "accent"), (".op-primary", "color", "on-accent"),
    (".op-primary", "border-color", "accent"),
    (".op-disabled", "background", "surface-2"), (".op-disabled", "border", "line-2"),
    (".op-disabled", "color", "ink-3"),
    (".foot-note", "color", "ink-3"),
    (".group.has-bg .group-title", "color", "text-on-wall"),
    (".group.has-bg .group-sub", "color", "text-on-wall"),
    (".group.has-bg .ct", "background", "glass"),
    (".kv-k", "color", "ink-2"), (".kv-v", "color", "ink"),
    (".op-danger", "background", "st-stop-bg"), (".op-danger", "color", "st-stop-ink"),
    (".detail-overview.has-bg .ct-name", "color", "text-on-wall"),
    (".link-status", "color", "ink-3"), (".link-status.is-ok", "color", "st-run-ink"),
    (".link-type", "background", "accent-soft"), (".link-type", "color", "accent-ink"),
    (".test-result.ok", "color", "st-run-ink"), (".test-result.fail", "color", "st-stop-ink"),
    (".hint-card", "background", "accent-soft"), (".hint-card", "color", "ink-2"),
    (".bk-item", "border", "card-border"), (".bk-item", "background", "surface-2"),
    (".bk-name", "color", "ink"),
    (".bk-kind", "background", "warn-bg"), (".bk-kind", "color", "warn"),
    (".bk-kind.newer", "background", "accent-soft"), (".bk-kind.newer", "color", "accent-ink"),
    (".bk-sub", "color", "ink-2"), (".bk-empty", "color", "ink-3"),
    (".conn-name", "color", "ink"),
    (".type-tag", "background", "accent-soft"), (".type-tag", "color", "accent-ink"),
    (".type-tag.is-proxy", "background", "st-run-bg"), (".type-tag.is-proxy", "color", "st-run-ink"),
    (".active-tag", "color", "accent"), (".conn-url", "color", "ink-2"),
    (".conn-note", "color", "ink-3"), (".conn-check", "color", "accent"),
    (".mini-btn", "background", "surface-2"), (".mini-btn", "color", "ink-2"),
    (".mini-danger", "background", "st-stop-bg"), (".mini-danger", "color", "st-stop-ink"),
    (".detect-label", "color", "ink-2"),
    (".detect-type", "background", "accent-soft"), (".detect-type", "color", "accent-ink"),
    (".adv-toggle", "border-top", "line-2"), (".adv-toggle", "color", "ink-2"),
    (".brand-name", "color", "ink"), (".brand-sub", "color", "ink-2"),
    (".brand-ver", "color", "ink-3"), (".license-text", "color", "ink-2"),
    (".about-sign", "color", "ink-3"), (".about-sign", "border-top", "line-2"),
]

# 渐变等复合值：整串精确替换（属性级规则处理不了）
RAW_SUBS = [
    ("linear-gradient(90deg,#7c8cff,#a88bff)",
     "linear-gradient(90deg,var(--accent,#7c8cff),var(--accent-2,#a88bff))"),
    ("linear-gradient(90deg,#f5a742,#ef6b6b)",
     "linear-gradient(90deg,var(--warn,#f5a742),var(--st-stop,#ef6b6b))"),
    ("linear-gradient(160deg, #ffffff 0%, #f7f8ff 100%)",
     "linear-gradient(160deg, var(--surface,#ffffff) 0%, var(--surface-2,#f7f8ff) 100%)"),
]

DECL_RE = re.compile(r"([a-zA-Z-]+)(\s*:\s*)([^;{}]+)")

# 按选择器特异性排序：更长（更具体）的选择器优先匹配。
# 例如 ".group.has-bg .group-title" 必须优先于 ".group-title"，
# 否则 has-bg 分组的白字会被当成普通标题的 ink 色，主题模式下一片白字全变深色。
_VAR_TABLE_SORTED = sorted(_VAR_TABLE, key=lambda t: -len(t[0]))


def apply_theme_vars(css):
    """把硬编码色替换成 var(--语义变量, 原值)。每条映射都必须命中，否则构建失败。"""
    hits = set()
    # 注释先暂存：每个 chunk 的头部注释会与首条规则的选择器粘连，
    # 导致「.ld-root」这类精确选择器匹配不上。处理完再原样放回。
    stash = []

    def stash_comment(m):
        stash.append(m.group(0))
        return "\x00C%d\x00" % (len(stash) - 1)

    css = COMMENT.sub(stash_comment, css)

    def rule_sub(m):
        sels, body = m.group(1), m.group(2)
        sels_clean = [re.sub(r"\x00C\d+\x00", "", s).strip() for s in sels.strip().split(",") if s.strip()]
        mapping = {}
        for suffix, prop, var in _VAR_TABLE_SORTED:
            if prop not in mapping:
                for s in sels_clean:
                    if s == suffix or s.endswith(" " + suffix):
                        mapping[prop] = var
                        hits.add((suffix, prop))
                        break
        if not mapping:
            return m.group(0)

        def decl_sub(d):
            prop, sep, val = d.group(1), d.group(2), d.group(3)
            p = prop.strip()
            if p in mapping:
                return "%s%svar(--%s, %s)" % (prop, sep, mapping[p], val.strip())
            return d.group(0)

        return sels + "{" + DECL_RE.sub(decl_sub, body) + "}"

    out = RULE.sub(rule_sub, css)
    missing = [t for t in _VAR_TABLE if (t[0], t[1]) not in hits]
    if missing:
        raise SystemExit("build_css: 以下语义变量映射未命中（WXSS 结构可能已变）：\n  " +
                         "\n  ".join("%s { %s }" % (m[0], m[1]) for m in missing))
    for old, new in RAW_SUBS:
        if old not in out:
            raise SystemExit("build_css: 复合值替换未命中：" + old)
        out = out.replace(old, new)
    # 注释放回原位
    out = re.sub(r"\x00C(\d+)\x00", lambda m: stash[int(m.group(1))], out)
    return out


def main():
    chunks = []
    with open(os.path.join(MP, GLOBAL), encoding="utf-8") as f:
        g = COMMENT.sub("", f.read())
    # 全局：只把「裸 page {」落到 .ld-root；不能误伤 .page {（正文容器）
    g = re.sub(r"(?m)^page\s*\{", ".ld-root {", g)
    chunks.append("/* ===== 全局 app.wxss（1:1 转换） ===== */\n" + convert_unit(g).strip())

    for name, rel in PAGES:
        with open(os.path.join(MP, rel), encoding="utf-8") as f:
            css = COMMENT.sub("", f.read())
        css = scope(css, ".scope-" + name)
        chunks.append("\n/* ===== %s.wxss（作用域 .scope-%s） ===== */\n%s"
                      % (name, name, convert_unit(css).strip()))

    out = "\n\n".join(chunks) + "\n"
    # APP 1.0.33：语义变量化（只在 APP 产物生效，小程序 WXSS 零改动）
    out = apply_theme_vars(out)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(out)
    print("wrote", OUT, len(out), "bytes")
    print("rpx remaining:", len(RPX.findall(out)))


if __name__ == "__main__":
    main()
