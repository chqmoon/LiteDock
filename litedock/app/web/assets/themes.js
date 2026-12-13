/* LiteDock 1.0.34 — 6 套质感主题（曜金 / 云母 / 霓虹 / 柑橘 / 石墨 / 纸墨）
   每套主题定义完整的 37 个语义变量，与 app.css 的 :root 一一对应，
   不允许任何一处漏网回到硬编码色值。纹理全部用纯 CSS / 内联 SVG，零图片资源。

   ★ 1.0.34 兼容映射：旧 5 套 key（morandi/aurora/tech/sakura/film）在旧配置里
     依然有效，resolve() 会把它们映射到最接近的新主题，避免用户升级后掉回自定义模式。
     用户当前 theme:"tech" → graphite（石墨电光，同为深色科技调性）。 */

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
    /* ① 曜金 Obsidian Luxe —— 近黑三层深灰 + 香槟金细线，暗夜仪表盘 */
    obsidian: {
      "group-style": "dark",
      "group-palette": ["#d9b26a","#9fb89a","#8aa7c4","#c49ab0","#b6a97e","#8fa8a2"],
      name: "曜金", en: "Obsidian", desc: "近黑底叠三层深灰，香槟金细线收边，暗夜高级感",
      vars: v({
        "page-bg": "#0b0d12",
        "glass": "rgba(30,35,45,.94)", "glass-strong": "rgba(38,44,56,.97)", "glass-chip": "rgba(26,30,39,.90)",
        "ink": "#f2ede2", "ink-2": "#bcb4a4", "ink-3": "#807a6f",
        "line": "rgba(217,178,106,.28)", "line-2": "rgba(255,255,255,.09)",
        "accent": "#d9b26a", "accent-2": "#f0d49a", "accent-soft": "rgba(217,178,106,.16)",
        "accent-line": "rgba(217,178,106,.50)", "accent-ink": "#f0d49a", "on-accent": "#14110c",
        "st-run": "#6fd9a8", "st-run-ink": "#a8f0cd", "st-run-bg": "rgba(111,217,168,.15)",
        "st-pause": "#e8b867", "st-pause-ink": "#ffd99a", "st-pause-bg": "rgba(232,184,103,.17)",
        "st-stop": "#737c8a", "st-stop-ink": "#a8b0bd", "st-stop-bg": "rgba(115,124,138,.20)",
        "warn": "#f0736a", "warn-bg": "rgba(240,115,106,.17)",
        "surface": "#181c24", "surface-2": "#222833", "text-on-wall": "#f2ede2", "btn-hover": "rgba(217,178,106,.14)",
        "card-border": "rgba(217,178,106,.28)", "card-shadow": "0 12px 28px rgba(0,0,0,.48)", "grain-op": ".10",
        "radius": "18px", "card-radius": "14px",
        "shadow": "0 12px 30px rgba(0,0,0,.50),0 2px 8px rgba(0,0,0,.30)",
        "shadow-hover": "0 20px 44px rgba(0,0,0,.60)"
      })
    },

    /* ② 云母 Mica Layers —— 暖白底多层悬浮 + 双层柔和阴影，冷蓝灰点缀 */
    mica: {
      "group-style": "light",
      "group-palette": ["#6b86a8","#7fa89a","#a894b8","#c4a07a","#8fa3b8","#a8b4a0"],
      name: "云母", en: "Mica", desc: "暖白底多层悬浮，双层柔影拉开层次，冷蓝灰点缀",
      vars: v({
        "page-bg": "#f1efea",
        "glass": "rgba(255,255,255,.90)", "glass-strong": "#ffffff", "glass-chip": "rgba(247,245,240,.94)",
        "ink": "#2c3138", "ink-2": "#626c77", "ink-3": "#97a0aa",
        "line": "rgba(255,255,255,.92)", "line-2": "rgba(44,49,56,.12)",
        "accent": "#6b86a8", "accent-2": "#9ab0c6", "accent-soft": "rgba(107,134,168,.14)",
        "accent-line": "rgba(107,134,168,.42)", "accent-ink": "#4a6280", "on-accent": "#ffffff",
        "st-run": "#4f9e7b", "st-run-ink": "#34735a", "st-run-bg": "rgba(79,158,123,.14)",
        "st-pause": "#c99245", "st-pause-ink": "#96681f", "st-pause-bg": "rgba(201,146,69,.16)",
        "st-stop": "#9aa3ac", "st-stop-ink": "#6e7a85", "st-stop-bg": "rgba(154,163,172,.18)",
        "warn": "#d96a5a", "warn-bg": "rgba(217,106,90,.15)",
        "surface": "#ffffff", "surface-2": "#f7f5f0", "text-on-wall": "#2c3138", "btn-hover": "#f7f5f0",
        "card-border": "rgba(255,255,255,.85)", "card-shadow": "0 2px 4px rgba(44,49,56,.05),0 10px 24px rgba(44,49,56,.08)", "grain-op": ".08",
        "radius": "20px", "card-radius": "16px",
        "shadow": "0 2px 4px rgba(44,49,56,.05),0 12px 28px rgba(44,49,56,.10)",
        "shadow-hover": "0 18px 40px rgba(44,49,56,.16)"
      })
    },

    /* ③ 霓虹 Neon Noir —— 深紫底双霓虹光晕 + 细网格，青×品红对冲 */
    neon: {
      "group-style": "dark",
      "group-palette": ["#00e0d0","#ff4fa3","#8b7bff","#ffc24a","#45e6a0","#c77dff"],
      name: "霓虹", en: "Neon", desc: "深紫底双霓虹光晕配细网格，青与品红对冲，冲击最强",
      vars: v({
        "page-bg": "#100a22",
        "glass": "rgba(37,25,71,.90)", "glass-strong": "rgba(45,30,84,.96)", "glass-chip": "rgba(27,17,54,.92)",
        "ink": "#f5f0ff", "ink-2": "#c4b5e0", "ink-3": "#8b7bae",
        "line": "rgba(0,224,208,.24)", "line-2": "rgba(255,255,255,.12)",
        "accent": "#00e0d0", "accent-2": "#ff4fa3", "accent-soft": "rgba(0,224,208,.15)",
        "accent-line": "rgba(0,224,208,.45)", "accent-ink": "#7ff5ea", "on-accent": "#0a0618",
        "st-run": "#45e6a0", "st-run-ink": "#9af7c8", "st-run-bg": "rgba(69,230,160,.15)",
        "st-pause": "#ffc24a", "st-pause-ink": "#ffe0a0", "st-pause-bg": "rgba(255,194,74,.17)",
        "st-stop": "#7a6e9e", "st-stop-ink": "#ae9fcf", "st-stop-bg": "rgba(122,110,158,.22)",
        "warn": "#ff5c7a", "warn-bg": "rgba(255,92,122,.18)",
        "surface": "#1b1136", "surface-2": "#251947", "text-on-wall": "#ffffff", "btn-hover": "rgba(255,255,255,.12)",
        "card-border": "rgba(0,224,208,.30)", "card-shadow": "0 0 22px rgba(0,224,208,.12),0 12px 30px rgba(0,0,0,.50)", "grain-op": ".10",
        "radius": "20px", "card-radius": "18px",
        "shadow": "0 0 22px rgba(0,224,208,.13),0 12px 30px rgba(0,0,0,.50)",
        "shadow-hover": "0 0 34px rgba(0,224,208,.22),0 20px 48px rgba(0,0,0,.60)"
      })
    },

    /* ④ 柑橘气泡 Citrus Soda —— 奶油白 + 珊瑚橙/薄荷绿，大圆角彩色柔光 */
    citrus: {
      "group-style": "light",
      "group-palette": ["#c98a6a","#7aa892","#d0a860","#8a9ec4","#b68a8a","#96ae90"],
      name: "柑橘气泡", en: "Citrus", desc: "奶油白配珊瑚橙与薄荷绿，大圆角彩色柔光，明快年轻",
      vars: v({
        "page-bg": "#fff6ec",
        "glass": "rgba(255,255,255,.92)", "glass-strong": "#ffffff", "glass-chip": "rgba(255,240,226,.95)",
        "ink": "#3b2e27", "ink-2": "#7a6558", "ink-3": "#ab9687",
        "line": "rgba(255,255,255,.95)", "line-2": "rgba(59,46,39,.11)",
        "accent": "#f4703c", "accent-2": "#fdba5b", "accent-soft": "rgba(244,112,60,.14)",
        "accent-line": "rgba(244,112,60,.42)", "accent-ink": "#c4521f", "on-accent": "#ffffff",
        "st-run": "#52b788", "st-run-ink": "#2e805c", "st-run-bg": "rgba(82,183,136,.14)",
        "st-pause": "#f0a93c", "st-pause-ink": "#b87a13", "st-pause-bg": "rgba(240,169,60,.17)",
        "st-stop": "#b5a79b", "st-stop-ink": "#82766c", "st-stop-bg": "rgba(181,167,155,.20)",
        "warn": "#e5484d", "warn-bg": "rgba(229,72,77,.15)",
        "surface": "#ffffff", "surface-2": "#fff0e2", "text-on-wall": "#3b2e27", "btn-hover": "#fff0e2",
        "card-border": "rgba(255,255,255,.90)", "card-shadow": "0 10px 26px rgba(244,112,60,.12)", "grain-op": ".06",
        "radius": "24px", "card-radius": "20px",
        "shadow": "0 10px 26px rgba(244,112,60,.12),0 2px 6px rgba(59,46,39,.06)",
        "shadow-hover": "0 18px 40px rgba(244,112,60,.20)"
      })
    },

    /* ⑤ 石墨电光 Graphite Volt —— 石墨灰刻度网格 + 电光绿唯一焦点，精密仪表盘 */
    graphite: {
      "group-style": "dark",
      "group-palette": ["#a3e635","#4ade80","#fbbf24","#38bdf8","#c084fc","#fb7185"],
      name: "石墨电光", en: "Graphite", desc: "石墨灰层叠配刻度网格，电光绿点睛，冷峻精密",
      vars: v({
        "page-bg": "#121517",
        "glass": "rgba(38,43,47,.94)", "glass-strong": "rgba(44,50,55,.97)", "glass-chip": "rgba(28,32,35,.92)",
        "ink": "#eaeeeb", "ink-2": "#a8b2ac", "ink-3": "#6e7873",
        "line": "rgba(163,230,53,.22)", "line-2": "rgba(255,255,255,.09)",
        "accent": "#a3e635", "accent-2": "#d9f99d", "accent-soft": "rgba(163,230,53,.14)",
        "accent-line": "rgba(163,230,53,.42)", "accent-ink": "#c6f46b", "on-accent": "#101408",
        "st-run": "#a3e635", "st-run-ink": "#d4f77a", "st-run-bg": "rgba(163,230,53,.14)",
        "st-pause": "#fbbf24", "st-pause-ink": "#ffdb7a", "st-pause-bg": "rgba(251,191,36,.16)",
        "st-stop": "#6b7280", "st-stop-ink": "#9ca3af", "st-stop-bg": "rgba(107,114,128,.24)",
        "warn": "#fb7185", "warn-bg": "rgba(251,113,133,.18)",
        "surface": "#1c2023", "surface-2": "#262b2f", "text-on-wall": "#eaeeeb", "btn-hover": "rgba(163,230,53,.10)",
        "card-border": "rgba(163,230,53,.24)", "card-shadow": "0 10px 26px rgba(0,0,0,.50)", "grain-op": ".08",
        "radius": "12px", "card-radius": "10px",
        "shadow": "0 10px 26px rgba(0,0,0,.50),0 2px 6px rgba(0,0,0,.30)",
        "shadow-hover": "0 18px 40px rgba(0,0,0,.62)"
      })
    },

    /* ⑥ 纸墨朱砂 Ink & Seal —— 宣纸暖白 + 墨色正文 + 朱砂红点睛，方正印章感 */
    ink: {
      "group-style": "light",
      "group-palette": ["#6e6a5f","#5f735f","#7a6a52","#5a6472","#6b6266","#6d7260"],
      name: "纸墨朱砂", en: "Ink & Seal", desc: "宣纸暖白与墨色正文，朱砂点睛，方正印章感最特别",
      vars: v({
        "page-bg": "#f5f1e8",
        "glass": "rgba(253,251,245,.95)", "glass-strong": "#fdfbf5", "glass-chip": "rgba(239,233,220,.95)",
        "ink": "#26231f", "ink-2": "#5e574d", "ink-3": "#948a7c",
        "line": "rgba(38,35,31,.09)", "line-2": "rgba(38,35,31,.16)",
        "accent": "#b93a32", "accent-2": "#d4705f", "accent-soft": "rgba(185,58,50,.10)",
        "accent-line": "rgba(185,58,50,.38)", "accent-ink": "#95302a", "on-accent": "#fffaf3",
        "st-run": "#4f7355", "st-run-ink": "#35543a", "st-run-bg": "rgba(79,115,85,.13)",
        "st-pause": "#b8863c", "st-pause-ink": "#8a6223", "st-pause-bg": "rgba(184,134,60,.16)",
        "st-stop": "#8a8278", "st-stop-ink": "#645d53", "st-stop-bg": "rgba(138,130,120,.18)",
        "warn": "#c0392b", "warn-bg": "rgba(192,57,43,.14)",
        "surface": "#fdfbf5", "surface-2": "#efe9dc", "text-on-wall": "#26231f", "btn-hover": "#efe9dc",
        "card-border": "rgba(38,35,31,.12)", "card-shadow": "0 2px 10px rgba(38,35,31,.08)", "grain-op": ".18",
        "radius": "10px", "card-radius": "8px",
        "shadow": "0 2px 10px rgba(38,35,31,.08),0 1px 3px rgba(38,35,31,.06)",
        "shadow-hover": "0 8px 24px rgba(38,35,31,.14)"
      })
    }
  };

  /* 旧 key → 新主题兼容映射（用户旧配置不失效，自动落到最接近的新主题） */
  var LEGACY = {
    morandi: "mica",
    aurora: "neon",
    tech: "graphite",
    sakura: "citrus",
    film: "ink"
  };

  function resolve(key) {
    if (THEMES[key]) return key;
    if (LEGACY[key] && THEMES[LEGACY[key]]) return LEGACY[key];
    return "obsidian";
  }

  var DEFAULT_THEME = "obsidian";
  var ORDER = ["obsidian", "mica", "neon", "citrus", "graphite", "ink"];

  function list() {
    return ORDER.map(function (k) {
      var t = THEMES[k];
      return {
        key: k, name: t.name, en: t.en, desc: t.desc,
        preview: { bg: t.vars["page-bg"], card: t.vars["glass-strong"], accent: t.vars["accent"] }
      };
    });
  }
  function get(key) { return THEMES[resolve(key)].vars; }
  function groupPalette(key) { return THEMES[resolve(key)]["group-palette"] || []; }
  function groupStyle(key) { return THEMES[resolve(key)]["group-style"] || "light"; }
  function has(key) { return !!(THEMES[key] || (LEGACY[key] && THEMES[LEGACY[key]])); }
  function bodyClass(key) { return "theme-" + resolve(key); }
  function varKeys() { return VAR_KEYS.slice(); }
  /* 清理 body 主题类时要用：新 6 套 + 旧 5 套全覆盖，避免切主题残留旧类 */
  function allKeys() { return ORDER.concat(["morandi", "aurora", "tech", "sakura", "film"]); }

  global.LDThemes = {
    list: list, get: get, groupPalette: groupPalette, groupStyle: groupStyle,
    has: has, resolve: resolve, bodyClass: bodyClass, varKeys: varKeys, allKeys: allKeys,
    DEFAULT_THEME: DEFAULT_THEME, ORDER: ORDER, LEGACY: LEGACY
  };
})(typeof window !== "undefined" ? window : globalThis);
