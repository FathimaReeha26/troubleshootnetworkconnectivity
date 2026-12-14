import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import {
  DEFAULT_THEME,
  THEME_STORAGE_KEY,
  applyTheme,
  getInitialTheme,
  useTheme,
} from "./theme.js";

function createMockStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
  };
}

function createMockDocument() {
  const attrs = new Map();
  return {
    documentElement: {
      setAttribute(name, value) {
        attrs.set(name, value);
      },
      getAttribute(name) {
        return attrs.get(name) ?? null;
      },
    },
  };
}

test("first visit defaults to dark when localStorage has no saved value", () => {
  const storage = createMockStorage();
  globalThis.localStorage = storage;

  let hookResult;
  function Probe() {
    hookResult = useTheme();
    return React.createElement("span", null, hookResult.theme);
  }
  const html = renderToStaticMarkup(React.createElement(Probe));

  assert.equal(DEFAULT_THEME, "dark");
  assert.equal(getInitialTheme(storage), "dark");
  assert.equal(hookResult.theme, "dark");
  assert.equal(html, "<span>dark</span>");
});

test("saved light choice in localStorage overrides dark default", () => {
  const storage = createMockStorage({ [THEME_STORAGE_KEY]: "light" });
  globalThis.localStorage = storage;

  let hookResult;
  function Probe() {
    hookResult = useTheme();
    return React.createElement("span", null, hookResult.theme);
  }
  const html = renderToStaticMarkup(React.createElement(Probe));

  assert.equal(getInitialTheme(storage), "light");
  assert.equal(hookResult.theme, "light");
  assert.equal(html, "<span>light</span>");
});

test("applyTheme sets data-theme on html and persists choice in localStorage", () => {
  const storage = createMockStorage();
  const doc = createMockDocument();

  applyTheme("dark", doc, storage);
  assert.equal(doc.documentElement.getAttribute("data-theme"), "dark");
  assert.equal(storage.getItem(THEME_STORAGE_KEY), "dark");

  applyTheme("light", doc, storage);
  assert.equal(doc.documentElement.getAttribute("data-theme"), "light");
  assert.equal(storage.getItem(THEME_STORAGE_KEY), "light");
  assert.equal(getInitialTheme(storage), "light");
});

test("invalid stored value falls back to dark", () => {
  const storage = createMockStorage({ [THEME_STORAGE_KEY]: "sepia" });
  assert.equal(getInitialTheme(storage), "dark");
});
