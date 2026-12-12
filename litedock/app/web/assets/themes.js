/* LiteDock 1.0.33 — 5 套预设质感主题
   每套主题定义完整的语义变量（不允许任何一处漏网回到硬编码色值），
   变量清单与 app.css 的 :root 语义变量一一对应。
   纹理全部用纯 CSS / 内联 SVG 实现，零图片资源，Docker 镜像体积零增长。 */

(function (global) {
  "use strict";

  /* 语义变量全集：主题必须逐项定义，缺项在验证脚本里会被抓出来 */
  var VAR_KEYS = [
    "page-bg", "on-accent", "accent-soft", "accent-line", "accent-ink", "accent-2",
    "st-run", "st-run-ink", "st-run-bg",
    "st-pause", "st-pause-ink", "st-pause-bg",
    "st-stop", "st-stop-ink", "st-stop-bg",
    "warn", "warn-bg", "surface", "surface-2", "text-on-wall", "btn-hover",
    "card-border", "card-shadow", "grain-op",
    "glass", "glass-strong", "glass-chip",
    "ink", "ink-2", "ink-3", "line", "line-2", "accent",
    "radius", "card-radius", "shadow", "shadow-hover"
  ];

  function v(o) { return o; }

  var THEMES = {
    /* ① 莫兰迪 Morandi —— 低饱和灰调 + 颗粒噪点 + 内嵌高光边 */
    morandi: {
      "group-style": "light",
      "group-palette": ["#8f9a8c","#b3ab9c","#9a9aa8","#a8907f","#8fa3a3","#b09a86"],
      name: "莫兰迪",
      en: "Morandi",
      desc: "低饱和灰调，克制高级，长时间看不累",
      vars: v({
        "page-bg": "#e9e6e1",
        "glass": "rgba(252,251,249,.92)",
        "glass-strong": "rgba(255,254,252,.97)",
        "glass-chip": "rgba(244,241,236,.88)",
        "ink": "#3d3a35",
        "ink-2": "#6d675f",
        "ink-3": "#9b948a",
        "line": "rgba(255,255,255,.72)",
        "line-2": "rgba(90,82,70,.13)",
        "accent": "#8f9a8c",
        "accent-2": "#b3ab9c",
        "accent-soft": "rgba(143,154,140,.18)",
        "accent-line": "rgba(143,154,140,.5)",
        "accent-ink": "#5f6b5d",
        "on-accent": "#ffffff",
        "st-run": "#7d9b7a",
        "st-run-ink": "#54704f",
        "st-run-bg": "rgba(125,155,122,.16)",
        "st-pause": "#c2a06a",
        "st-pause-ink": "#8a6f42",
        "st-pause-bg": "rgba(194,160,106,.18)",
        "st-stop": "#a8a49b",
        "st-stop-ink": "#77736b",
        "st-stop-bg": "rgba(168,164,155,.18)",
        "warn": "#b5793f",
        "warn-bg": "rgba(181,121,63,.16)",
        "surface": "#fbfaf7",
        "surface-2": "#f2efe9",
        "text-on-wall": "#3d3a35",
        "btn-hover": "#ffffff",
        "card-border": "rgba(255,255,255,.78)",
        "card-shadow": "0 4px 16px rgba(90,82,70,.12)",
        "grain-op": ".2",
        "radius": "18px",
        "card-radius": "14px",
        "shadow": "0 10px 30px rgba(90,82,70,.14),0 2px 6px rgba(90,82,70,.06)",
        "shadow-hover": "0 18px 40px rgba(90,82,70,.20)"
      })
    },

    /* ② 极光 Aurora Glass —— 双色光晕 + 真毛玻璃（通透流光，最贴近现有质感） */
    aurora: {
      "group-style": "dark",
      "group-palette": ["#8b9bff","#c39bff","#4be0c0","#ff9ec4","#5b8cff","#ffc861"],
      name: "极光",
      en: "Aurora",
      desc: "双色光晕配真毛玻璃，通透有流光感",
      vars: v({
        "page-bg": "#141a33",
        "glass": "rgba(255,255,255,.14)",
        "glass-strong": "rgba(255,255,255,.20)",
        "glass-chip": "rgba(255,255,255,.12)",
        "ink": "#eef1ff",
        "ink-2": "#c2c8e4",
        "ink-3": "#8f97bd",
        "line": "rgba(255,255,255,.20)",
        "line-2": "rgba(255,255,255,.12)",
        "accent": "#8b9bff",
        "accent-2": "#c39bff",
        "accent-soft": "rgba(139,155,255,.20)",
        "accent-line": "rgba(139,155,255,.45)",
        "accent-ink": "#aab5ff",
        "on-accent": "#10142a",
        "st-run": "#4be09a",
        "st-run-ink": "#8ff0bd",
        "st-run-bg": "rgba(75,224,154,.18)",
        "st-pause": "#ffc861",
        "st-pause-ink": "#ffd98f",
        "st-pause-bg": "rgba(255,200,97,.18)",
        "st-stop": "#9aa3b6",
        "st-stop-ink": "#c3c9d6",
        "st-stop-bg": "rgba(154,163,182,.18)",
        "warn": "#ff8f6b",
        "warn-bg": "rgba(255,143,107,.18)",
        "surface": "rgba(255,255,255,.12)",
        "surface-2": "rgba(255,255,255,.09)",
        "text-on-wall": "#ffffff",
        "btn-hover": "rgba(255,255,255,.24)",
        "card-border": "rgba(255,255,255,.26)",
        "card-shadow": "0 6px 22px rgba(6,10,28,.30)",
        "grain-op": ".16",
        "radius": "22px",
        "card-radius": "18px",
        "shadow": "0 12px 36px rgba(6,10,28,.34),0 2px 8px rgba(6,10,28,.18)",
        "shadow-hover": "0 20px 48px rgba(6,10,28,.46)"
      })
    },

    /* ③ 科技蓝 Tech Blue —— 深空底 + 网格线 + 青色辉光描边 + 渐变状态条 */
    tech: {
      "group-style": "dark",
      "group-palette": ["#40e0ff","#5b8cff","#3ce08a","#c07aff","#ffc247","#ff7a6b"],
      name: "科技蓝",
      en: "Tech Blue",
      desc: "深空网格底，锐利未来感，运维人的调性",
      vars: v({
        "page-bg": "#070c18",
        "glass": "rgba(16,26,48,.86)",
        "glass-strong": "rgba(20,32,58,.92)",
        "glass-chip": "rgba(30,46,80,.7)",
        "ink": "#dbe6f7",
        "ink-2": "#93a6c6",
        "ink-3": "#5f7295",
        "line": "rgba(90,150,220,.24)",
        "line-2": "rgba(90,150,220,.18)",
        "accent": "#40e0ff",
        "accent-2": "#5b8cff",
        "accent-soft": "rgba(64,224,255,.14)",
        "accent-line": "rgba(64,224,255,.42)",
        "accent-ink": "#7ee7ff",
        "on-accent": "#04121c",
        "st-run": "#3ce08a",
        "st-run-ink": "#8ef0b8",
        "st-run-bg": "rgba(60,224,138,.16)",
        "st-pause": "#ffc247",
        "st-pause-ink": "#ffd894",
        "st-pause-bg": "rgba(255,194,71,.16)",
        "st-stop": "#5b6b85",
        "st-stop-ink": "#93a3bd",
        "st-stop-bg": "rgba(91,107,133,.2)",
        "warn": "#ff7a6b",
        "warn-bg": "rgba(255,122,107,.18)",
        "surface": "rgba(20,32,58,.92)",
        "surface-2": "rgba(28,44,74,.6)",
        "text-on-wall": "#dbe6f7",
        "btn-hover": "rgba(64,224,255,.20)",
        "card-border": "rgba(64,224,255,.24)",
        "card-shadow": "0 6px 20px rgba(0,0,0,.45),0 0 0 1px rgba(64,224,255,.06)",
        "grain-op": ".12",
        "radius": "16px",
        "card-radius": "12px",
        "shadow": "0 10px 30px rgba(0,0,0,.50),0 0 18px rgba(64,224,255,.07)",
        "shadow-hover": "0 18px 44px rgba(0,0,0,.62),0 0 26px rgba(64,224,255,.16)"
      })
    },

    /* ④ 二次元 Sakura Pop —— 波点纹理 + 粉色描边 + 硬阴影（糖果感、活泼） */
    sakura: {
      "group-style": "light",
      "group-palette": ["#ff5c96","#ff9ec4","#7bc8f0","#ffd166","#9d8cff","#5ed6b0"],
      name: "二次元",
      en: "Sakura",
      desc: "波点糖果底，硬阴影描边，活泼有活力",
      vars: v({
        "page-bg": "#fff5f8",
        "glass": "rgba(255,255,255,.90)",
        "glass-strong": "#ffffff",
        "glass-chip": "rgba(255,240,246,.94)",
        "ink": "#4a3038",
        "ink-2": "#8a6470",
        "ink-3": "#b596a2",
        "line": "rgba(255,124,166,.34)",
        "line-2": "rgba(255,124,166,.22)",
        "accent": "#ff5c96",
        "accent-2": "#ff9ec4",
        "accent-soft": "rgba(255,124,166,.16)",
        "accent-line": "rgba(255,92,150,.45)",
        "accent-ink": "#d63f79",
        "on-accent": "#ffffff",
        "st-run": "#4cc98a",
        "st-run-ink": "#2e8f5c",
        "st-run-bg": "rgba(76,201,138,.16)",
        "st-pause": "#f5a83c",
        "st-pause-ink": "#b97516",
        "st-pause-bg": "rgba(245,168,60,.18)",
        "st-stop": "#b9a3ad",
        "st-stop-ink": "#836c78",
        "st-stop-bg": "rgba(185,163,173,.2)",
        "warn": "#ef4b6b",
        "warn-bg": "rgba(239,75,107,.16)",
        "surface": "#ffffff",
        "surface-2": "rgba(255,235,243,.7)",
        "text-on-wall": "#4a3038",
        "btn-hover": "#fff0f6",
        "card-border": "rgba(255,124,166,.34)",
        "card-shadow": "3px 3px 0 rgba(255,124,166,.30),5px 5px 0 rgba(255,124,166,.16)",
        "grain-op": ".14",
        "radius": "20px",
        "card-radius": "16px",
        "shadow": "3px 3px 0 rgba(255,124,166,.30),5px 5px 0 rgba(255,124,166,.16)",
        "shadow-hover": "5px 5px 0 rgba(255,124,166,.34),8px 8px 0 rgba(255,124,166,.18)"
      })
    },

    /* ⑤ 日系胶片 Film —— 暖调 + 重颗粒 + 手账纸质感 + 柔阴影（文艺治愈） */
    film: {
      "group-style": "light",
      "group-palette": ["#c2703f","#8f9a6a","#7a9bb0","#b0899b","#c9a24a","#6f9a8c"],
      name: "日系胶片",
      en: "Film",
      desc: "暖调手账纸质感，重颗粒，文艺治愈",
      vars: v({
        "page-bg": "#f4ede0",
        "glass": "rgba(253,248,238,.93)",
        "glass-strong": "#fdfaf3",
        "glass-chip": "rgba(243,232,214,.9)",
        "ink": "#4a3d31",
        "ink-2": "#7d6a58",
        "ink-3": "#a8987f",
        "line": "rgba(255,255,255,.7)",
        "line-2": "rgba(122,96,64,.15)",
        "accent": "#c2703f",
        "accent-2": "#e0a870",
        "accent-soft": "rgba(194,112,63,.15)",
        "accent-line": "rgba(194,112,63,.42)",
        "accent-ink": "#9a5730",
        "on-accent": "#ffffff",
        "st-run": "#7d9b6f",
        "st-run-ink": "#56734b",
        "st-run-bg": "rgba(125,155,111,.16)",
        "st-pause": "#cf9a45",
        "st-pause-ink": "#96661f",
        "st-pause-bg": "rgba(207,154,69,.18)",
        "st-stop": "#a89b88",
        "st-stop-ink": "#786c5c",
        "st-stop-bg": "rgba(168,155,136,.2)",
        "warn": "#c4553f",
        "warn-bg": "rgba(196,85,63,.16)",
        "surface": "#fdfaf3",
        "surface-2": "rgba(240,228,208,.75)",
        "text-on-wall": "#4a3d31",
        "btn-hover": "#fffdf8",
        "card-border": "rgba(255,255,255,.75)",
        "card-shadow": "0 6px 20px rgba(122,96,64,.16),0 1px 3px rgba(122,96,64,.10)",
        "grain-op": ".24",
        "radius": "16px",
        "card-radius": "12px",
        "shadow": "0 10px 30px rgba(122,96,64,.18),0 2px 6px rgba(122,96,64,.10)",
        "shadow-hover": "0 18px 42px rgba(122,96,64,.26)"
      })
    }
  };

  /* 主题键白名单：非法 key 一律回落到 morandi，避免脏配置导致样式错乱 */
  var DEFAULT_THEME = "morandi";
  var ORDER = ["morandi", "aurora", "tech", "sakura", "film"];

  function list() {
    return ORDER.map(function (k) {
      var t = THEMES[k];
      return {
        key: k,
        name: t.name,
        en: t.en,
        desc: t.desc,
        preview: {
          bg: t.vars["page-bg"],
          card: t.vars["glass-strong"],
          accent: t.vars["accent"]
        }
      };
    });
  }

  function get(key) {
    return THEMES[key] && THEMES[key].vars ? THEMES[key].vars : THEMES[DEFAULT_THEME].vars;
  }

  /* 分组协调色盘：主题模式按序取色，保证多个分组配色协调且互不撞色 */
  function groupPalette(key) {
    var t = THEMES[key] || THEMES[DEFAULT_THEME];
    return t["group-palette"] || [];
  }

  /* 分组风格：light=淡雅渐变 + 深色标题（浅色主题）；dark=深色渐变 + 白字（深色主题） */
  function groupStyle(key) {
    var t = THEMES[key] || THEMES[DEFAULT_THEME];
    return t["group-style"] || "light";
  }

  function has(key) { return !!(THEMES[key] && THEMES[key].vars); }

  /* 主题键 → CSS 类名（body 上的 theme-<key>） */
  function bodyClass(key) { return "theme-" + key; }

  /* 完整语义变量清单（供验证脚本断言每套主题无漏项） */
  function varKeys() { return VAR_KEYS.slice(); }

  global.LDThemes = {
    list: list,
    get: get,
    groupPalette: groupPalette,
    groupStyle: groupStyle,
    has: has,
    bodyClass: bodyClass,
    varKeys: varKeys,
    DEFAULT_THEME: DEFAULT_THEME,
    ORDER: ORDER
  };
})(typeof window !== "undefined" ? window : globalThis);
