// Zero-dependency Korean 2-bulsik (두벌식) IME for Excalidraw text inputs.
// Lets users type composed Hangul inside terminal-browser panes where OS IME composition is unavailable.

const CHO = ["ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"];
const JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅘ", "ㅙ", "ㅚ", "ㅛ", "ㅜ", "ㅝ", "ㅞ", "ㅟ", "ㅠ", "ㅡ", "ㅢ", "ㅣ"];
const JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"];

const CHO_IDX = Object.fromEntries(CHO.map((c, i) => [c, i]));
const JUNG_IDX = Object.fromEntries(JUNG.map((v, i) => [v, i]));
const JONG_IDX = Object.fromEntries(JONG.map((c, i) => [c, i]));

const KEY_CONSONANT = {
  r: "ㄱ", R: "ㄲ", s: "ㄴ", S: "ㄴ", e: "ㄷ", E: "ㄸ", f: "ㄹ", F: "ㄹ",
  a: "ㅁ", A: "ㅁ", q: "ㅂ", Q: "ㅃ", t: "ㅅ", T: "ㅆ", d: "ㅇ", D: "ㅇ",
  w: "ㅈ", W: "ㅉ", c: "ㅊ", C: "ㅊ", z: "ㅋ", Z: "ㅋ", x: "ㅌ", X: "ㅌ",
  v: "ㅍ", V: "ㅍ", g: "ㅎ", G: "ㅎ",
};

const KEY_VOWEL = {
  k: "ㅏ", K: "ㅏ", o: "ㅐ", O: "ㅒ", i: "ㅑ", I: "ㅑ", j: "ㅓ", J: "ㅓ",
  p: "ㅔ", P: "ㅖ", u: "ㅕ", U: "ㅕ", h: "ㅗ", H: "ㅗ", y: "ㅛ", Y: "ㅛ",
  n: "ㅜ", N: "ㅜ", b: "ㅠ", B: "ㅠ", m: "ㅡ", M: "ㅡ", l: "ㅣ", L: "ㅣ",
};

const COMBINE_JUNG = {
  "ㅗㅏ": "ㅘ", "ㅗㅐ": "ㅙ", "ㅗㅣ": "ㅚ",
  "ㅜㅓ": "ㅝ", "ㅜㅔ": "ㅞ", "ㅜㅣ": "ㅟ",
  "ㅡㅣ": "ㅢ",
};
const SPLIT_JUNG = Object.fromEntries(Object.entries(COMBINE_JUNG).map(([k, v]) => [v, [k[0], k[1]]]));

const COMBINE_JONG = {
  "ㄱㅅ": "ㄳ", "ㄴㅈ": "ㄵ", "ㄴㅎ": "ㄶ",
  "ㄹㄱ": "ㄺ", "ㄹㅁ": "ㄻ", "ㄹㅂ": "ㄼ", "ㄹㅅ": "ㄽ", "ㄹㅌ": "ㄾ", "ㄹㅍ": "ㄿ", "ㄹㅎ": "ㅀ",
  "ㅂㅅ": "ㅄ",
};
const SPLIT_JONG = Object.fromEntries(Object.entries(COMBINE_JONG).map(([k, v]) => [v, [k[0], k[1]]]));

function composeSyllable(cho, jung, jong) {
  if (cho && jung) {
    return String.fromCharCode(0xac00 + CHO_IDX[cho] * 588 + JUNG_IDX[jung] * 28 + (jong ? JONG_IDX[jong] : 0));
  }
  return cho || jung || "";
}

export function createHangulIME() {
  let cho = null;
  let jung = null;
  let jong = null;

  const isComposing = () => Boolean(cho || jung);
  const current = () => composeSyllable(cho, jung, jong);
  const reset = () => { cho = null; jung = null; jong = null; };

  function feedKey(key) {
    if (key in KEY_CONSONANT) {
      const c = KEY_CONSONANT[key];
      if (!cho && !jung) {
        cho = c;
        return { handled: true, replacePrev: false, text: c };
      }
      if (cho && !jung) {
        const prev = cho;
        cho = c;
        return { handled: true, replacePrev: true, text: prev + c };
      }
      if (!cho && jung) {
        const prev = jung;
        cho = c;
        jung = null;
        return { handled: true, replacePrev: true, text: prev + c };
      }
      if (!jong) {
        if (c in JONG_IDX) {
          jong = c;
          return { handled: true, replacePrev: true, text: current() };
        }
        const prev = current();
        cho = c;
        jung = null;
        return { handled: true, replacePrev: true, text: prev + c };
      }
      const combined = COMBINE_JONG[jong + c];
      if (combined) {
        jong = combined;
        return { handled: true, replacePrev: true, text: current() };
      }
      const prev = current();
      cho = c;
      jung = null;
      jong = null;
      return { handled: true, replacePrev: true, text: prev + c };
    }

    if (key in KEY_VOWEL) {
      const v = KEY_VOWEL[key];
      if (!cho && !jung) {
        jung = v;
        return { handled: true, replacePrev: false, text: v };
      }
      if (cho && !jung) {
        jung = v;
        return { handled: true, replacePrev: true, text: current() };
      }
      if (!cho && jung) {
        const combined = COMBINE_JUNG[jung + v];
        if (combined) {
          jung = combined;
          return { handled: true, replacePrev: true, text: current() };
        }
        const prev = jung;
        jung = v;
        return { handled: true, replacePrev: true, text: prev + v };
      }
      if (!jong) {
        const combined = COMBINE_JUNG[jung + v];
        if (combined) {
          jung = combined;
          return { handled: true, replacePrev: true, text: current() };
        }
        const prev = current();
        cho = null;
        jung = v;
        return { handled: true, replacePrev: true, text: prev + v };
      }
      const split = SPLIT_JONG[jong];
      if (split) {
        const prev = composeSyllable(cho, jung, split[0]);
        cho = split[1];
        jung = v;
        jong = null;
        return { handled: true, replacePrev: true, text: prev + current() };
      }
      const prev = composeSyllable(cho, jung, null);
      cho = jong;
      jung = v;
      jong = null;
      return { handled: true, replacePrev: true, text: prev + current() };
    }

    return { handled: false, replacePrev: false, text: "" };
  }

  function backspace() {
    if (!isComposing()) return { handled: false, replacePrev: false, text: "" };
    if (jong) {
      const split = SPLIT_JONG[jong];
      jong = split ? split[0] : null;
      return { handled: true, replacePrev: true, text: current() };
    }
    if (jung) {
      const split = SPLIT_JUNG[jung];
      jung = split ? split[0] : null;
      return { handled: true, replacePrev: true, text: current() };
    }
    cho = null;
    return { handled: true, replacePrev: true, text: "" };
  }

  return { feedKey, backspace, reset, isComposing, current };
}

function isCanvasTextEditor(el) {
  return el?.tagName === "TEXTAREA" && el.dataset.type === "wysiwyg" && !el.readOnly && !el.disabled;
}

export function attachHangulIME(doc, { isEnabled, onToggle }) {
  const ime = createHangulIME();
  let composingEl = null;
  let composingPos = -1;
  let ownInput = null;

  const resetAll = () => {
    ime.reset();
    composingEl = null;
    composingPos = -1;
  };

  const applyEdit = (el, result) => {
    const val = el.value;
    const start = el.selectionStart ?? val.length;
    const end = el.selectionEnd ?? val.length;
    const replaceStart = result.replacePrev ? start - 1 : start;
    const nextValue = val.slice(0, replaceStart) + result.text + val.slice(end);
    const nextCaret = replaceStart + result.text.length;
    el.value = nextValue;
    el.setSelectionRange(nextCaret, nextCaret);
    if (ime.isComposing()) {
      composingEl = el;
      composingPos = nextCaret;
    } else {
      composingEl = null;
      composingPos = -1;
    }
    ownInput = new Event("input", { bubbles: true });
    el.dispatchEvent(ownInput);
    ownInput = null;
  };

  doc.addEventListener("keydown", (e) => {
    const el = doc.activeElement;
    if (!isCanvasTextEditor(el) || e.isComposing || e.key === "Process" || e.keyCode === 229
        || e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) {
      resetAll();
      return;
    }
    if (e.shiftKey && (e.code === "Space" || e.key === " ")) {
      e.preventDefault();
      e.stopPropagation();
      resetAll();
      if (!e.repeat) onToggle();
      return;
    }
    if (!isEnabled()) return;

    const start = el.selectionStart ?? el.value.length;
    const end = el.selectionEnd ?? el.value.length;
    if (el !== composingEl || start !== end || start !== composingPos
        || el.value.slice(start - 1, start) !== ime.current()) {
      resetAll();
    }

    if (e.key === "Backspace") {
      const res = ime.backspace();
      if (!res.handled) return;
      e.preventDefault();
      e.stopPropagation();
      applyEdit(el, res);
      return;
    }

    if (/^[a-z]$/i.test(e.key)) {
      const res = ime.feedKey(e.shiftKey ? e.key.toUpperCase() : e.key.toLowerCase());
      if (res.handled) {
        e.preventDefault();
        e.stopPropagation();
        applyEdit(el, res);
        return;
      }
    }

    if (e.key !== "Shift") {
      resetAll();
    }
  }, true);

  doc.addEventListener("pointerdown", resetAll, true);
  doc.addEventListener("blur", resetAll, true);
  doc.addEventListener("compositionstart", resetAll, true);
  doc.addEventListener("input", (event) => {
    if (event !== ownInput) resetAll();
  }, true);

  return { reset: resetAll };
}
