import assert from "node:assert/strict";
import test from "node:test";
import { attachHangulIME, createHangulIME } from "../excalibridge/viewer/hangul-ime.mjs";

function typeKeys(keys) {
  const ime = createHangulIME();
  let buf = "";
  for (const key of keys) {
    if (key === "Backspace") {
      const res = ime.backspace();
      if (res.handled) {
        buf = (res.replacePrev ? buf.slice(0, -1) : buf) + res.text;
      } else {
        buf = buf.slice(0, -1);
      }
      continue;
    }
    if (key.length === 1) {
      const res = ime.feedKey(key);
      if (res.handled) {
        buf = (res.replacePrev ? buf.slice(0, -1) : buf) + res.text;
        continue;
      }
    }
    ime.reset();
    if (key.length === 1) buf += key;
  }
  return buf;
}

test("composes basic Hangul words and spaces", () => {
  assert.equal(typeKeys([..."gksrmf"]), "한글");
  assert.equal(typeKeys([..."dkssudgktpdy!"]), "안녕하세요!");
  assert.equal(typeKeys([..."rkatkgkqslek"]), "감사합니다");
  assert.equal(typeKeys([..."gksrmf xptmxm"]), "한글 테스트");
});

test("handles double consonants and shifted vowels", () => {
  assert.equal(typeKeys([..."dkQk"]), "아빠");
  assert.equal(typeKeys([..."ehRoqlqnf"]), "도깨비불");
  assert.equal(typeKeys([..."dPtl"]), "예시");
  assert.equal(typeKeys([..."dO"]), "얘");
  assert.equal(typeKeys([..."Qkfmrp"]), "빠르게");
});

test("handles compound vowels and compound batchim with dokkaebibul split", () => {
  assert.equal(typeKeys([..."rhkdtk"]), "광사");
  assert.equal(typeKeys([..."dml"]), "의");
  assert.equal(typeKeys([..."ekfr"]), "닭");
  assert.equal(typeKeys([..."dlfrj"]), "일거");
  assert.equal(typeKeys([..."dlfrdj"]), "읽어");
  assert.equal(typeKeys([..."dkswdk"]), "앉아");
  assert.equal(typeKeys([..."djqtdj"]), "없어");
});

test("backspace deletes one jamo at a time during composition then falls back to char deletion", () => {
  assert.equal(typeKeys([..."ekfr", "Backspace"]), "달");
  assert.equal(typeKeys([..."ekfr", "Backspace", "Backspace"]), "다");
  assert.equal(typeKeys([..."ekfr", "Backspace", "Backspace", "Backspace"]), "ㄷ");
  assert.equal(typeKeys([..."ekfr", "Backspace", "Backspace", "Backspace", "Backspace"]), "");
  assert.equal(typeKeys([..."rhk", "Backspace"]), "고");
  assert.equal(typeKeys([..."gksrmf", "Backspace", "Backspace", "Backspace"]), "한");
  assert.equal(typeKeys([..."gksrmf", "Backspace", "Backspace", "Backspace", "Backspace"]), "");
});

test("standalone consonants and vowels compose properly", () => {
  assert.equal(typeKeys([..."zzz"]), "ㅋㅋㅋ");
  assert.equal(typeKeys([..."bbb"]), "ㅠㅠㅠ");
  assert.equal(typeKeys([..."hk"]), "ㅘ");
});

function mountEditor(t) {
  const doc = new EventTarget();
  class TextArea {
    tagName = "TEXTAREA";
    dataset = { type: "wysiwyg" };
    value = "";
    selectionStart = 0;
    selectionEnd = 0;
    setSelectionRange(start, end) {
      this.selectionStart = start;
      this.selectionEnd = end;
    }
    dispatchEvent(event) {
      doc.dispatchEvent(event);
    }
  }
  globalThis.HTMLTextAreaElement = TextArea;
  globalThis.HTMLInputElement = TextArea;
  t.after(() => {
    delete globalThis.HTMLTextAreaElement;
    delete globalThis.HTMLInputElement;
  });
  const editor = new TextArea();
  const toggle = t.mock.fn();
  doc.activeElement = editor;
  attachHangulIME(doc, { isEnabled: () => true, onToggle: toggle });
  const press = (key, options = {}) => {
    const event = Object.assign(new Event("keydown", { cancelable: true }), { key, ...options });
    return !doc.dispatchEvent(event);
  };
  return { doc, editor, press, toggle };
}

test("leaves color fields, canvas keys and native composition to the browser", (t) => {
  const { doc, editor, press, toggle } = mountEditor(t);
  const color = Object.assign(new editor.constructor(), { tagName: "INPUT", type: "text", value: "#abc" });
  color.setSelectionRange(4, 4);
  doc.activeElement = color;
  assert.equal(press("d"), false);
  doc.activeElement = { tagName: "CANVAS" };
  assert.equal(press(" ", { code: "Space", shiftKey: true }), false);
  doc.activeElement = editor;
  assert.equal(press("Process", { isComposing: true, code: "Space", shiftKey: true }), false);
  assert.equal(toggle.mock.callCount(), 0);
  assert.equal(press(" ", { code: "Space", shiftKey: true }), true);
  assert.equal(press(" ", { code: "Space", shiftKey: true, repeat: true }), true);
  assert.equal(toggle.mock.callCount(), 1);
});

test("starts a new composition after external edits and uses Shift rather than Caps Lock", (t) => {
  const { doc, editor, press } = mountEditor(t);
  assert.equal(press("R"), true);
  assert.equal(press("K"), true);
  assert.equal(editor.value, "가");
  editor.value = "한";
  doc.dispatchEvent(new Event("input"));
  assert.equal(press("s"), true);
  assert.equal(editor.value, "한ㄴ");
  editor.value = "한글";
  assert.equal(press("k"), true);
  assert.equal(editor.value, "한글ㅏ");
  assert.equal(press("r", { shiftKey: true }), true);
  assert.equal(editor.value, "한글ㅏㄲ");
});
