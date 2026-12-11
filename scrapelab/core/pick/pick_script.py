from typing import Final

PICK_STATE_KEY: Final[str] = "scrapelab.pick"
PICK_BANNER_TEXT: Final[str] = "Click the part of the page you want to scrape"
# Arguments: the most fields to propose (MAX_PICK_FIELDS), the longest selector
# (MAX_PICK_SELECTOR_CHARS), PICK_STATE_KEY and PICK_BANNER_TEXT. Answers true once armed;
# arming a page already waiting changes nothing.
# An element's selector is tag.class1.class2 (at most 3 classes that cssselect accepts).
# A classless element is described from its nearest classed ancestor at most
# MAX_ANCESTOR_STEPS levels up, through the chain of tags: article.product_pod > h3 > a.
# The repeat count N comes from the clicked element or its parent (MAX_REPEAT_START
# candidates): the lowest of them that matches 2 or more elements and holds a class, or
# failing that the lowest that repeats at all. The item is the highest candidate within
# MAX_CLIMB levels that matches exactly N elements. When neither the clicked element nor
# its parent repeats, the click was on a part that stands alone (a page title), and that
# part itself is the item: an element far above it that happens to repeat is not.
# The answer is left on window under Symbol.for(PICK_STATE_KEY) as plain JSON-able data:
# {"selector": str, "count": int, "fields": [{"name", "selector", "attribute"}, ...]}.
# A click the script cannot work with leaves {"selector": "", "count": 0, "fields": []}.
ARM_SCRIPT: Final[str] = """
const maxFields = arguments[0];
const maxSelectorChars = arguments[1];
const key = Symbol.for(arguments[2]);
const existing = window[key];
if (existing && typeof existing === "object" && existing.answer === null) {
  return true;
}
const MAX_CLIMB = 10;
const MAX_REPEAT_START = 2;
const MAX_CLASSES = 3;
const MAX_PREFIX_STEPS = 3;
const MAX_ANCESTOR_STEPS = 4;
const MAX_TAG_CHARS = 40;
const MAX_CLASS_CHARS = 60;
const MAX_SCANNED = 500;
const MAX_CHILD_NODES = 50;
const MAX_NAME_CHARS = 40;
const CLASS_NAME = /^[A-Za-z_][A-Za-z0-9_-]*$/;
const TAG_NAME = /^[a-z][a-z0-9-]*$/;
const HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"];
const BLOCKED = ["mousedown", "mouseup", "pointerdown", "pointerup", "auxclick",
                 "dblclick", "submit"];
const state = {answer: null};
window[key] = state;
const banner = document.createElement("div");
banner.textContent = arguments[3];
Object.assign(banner.style, {
  position: "fixed", top: "0", left: "0", right: "0", zIndex: "2147483647",
  pointerEvents: "none", background: "#0b6e63", color: "#ffffff", padding: "8px 12px",
  font: "600 15px/1.4 system-ui, sans-serif", textAlign: "center",
  boxShadow: "0 2px 6px rgba(0, 0, 0, 0.3)",
});
const box = document.createElement("div");
Object.assign(box.style, {
  position: "fixed", zIndex: "2147483646", pointerEvents: "none", display: "none",
  border: "3px solid #0b6e63", background: "rgba(11, 110, 99, 0.12)",
  boxSizing: "border-box",
});
let pointed = null;

function isPage(element) {
  return !element || element.nodeType !== 1 || element === document.documentElement
    || element === document.body;
}
function stepOf(element) {
  const tag = element.localName;
  if (typeof tag !== "string" || tag.length > MAX_TAG_CHARS || !TAG_NAME.test(tag)) {
    return null;
  }
  const classes = [];
  for (const name of Array.from(element.classList)) {
    if (classes.length >= MAX_CLASSES) {
      break;
    }
    const usable = name.length <= MAX_CLASS_CHARS && CLASS_NAME.test(name);
    if (usable && !classes.includes(name)) {
      classes.push(name);
    }
  }
  return tag + classes.map((name) => "." + name).join("");
}
function candidateOf(element) {
  const own = stepOf(element);
  if (own === null) {
    return null;
  }
  if (own.includes(".")) {
    return {selector: own, classy: true};
  }
  let path = own;
  let parent = element.parentElement;
  for (let level = 0; level < MAX_ANCESTOR_STEPS && !isPage(parent); level += 1) {
    const step = stepOf(parent);
    if (step === null) {
      break;
    }
    path = step + " > " + path;
    if (path.length > maxSelectorChars) {
      break;
    }
    if (step.includes(".")) {
      return {selector: path, classy: true};
    }
    parent = parent.parentElement;
  }
  return {selector: own, classy: false};
}
function countOf(selector) {
  try {
    return document.querySelectorAll(selector).length;
  } catch (error) {
    return 0;
  }
}
function uniqueOf(clicked) {
  let selector = stepOf(clicked);
  if (selector === null) {
    return null;
  }
  let count = countOf(selector);
  let element = clicked;
  for (let step = 0; step < MAX_PREFIX_STEPS && count !== 1; step += 1) {
    const parent = element.parentElement;
    if (!parent || parent === document.documentElement) {
      break;
    }
    const prefix = stepOf(parent);
    if (prefix === null || prefix.length + 3 + selector.length > maxSelectorChars) {
      break;
    }
    selector = prefix + " > " + selector;
    count = countOf(selector);
    element = parent;
  }
  return count >= 1 ? {element: clicked, selector: selector, count: count} : null;
}
function itemOf(clicked) {
  const chain = [];
  let element = clicked;
  for (let level = 0; level <= MAX_CLIMB && !isPage(element); level += 1) {
    const candidate = candidateOf(element);
    if (candidate !== null) {
      const count = countOf(candidate.selector);
      chain.push({element: element, selector: candidate.selector, classy: candidate.classy,
                  count: count});
    }
    element = element.parentElement;
  }
  const near = chain.slice(0, MAX_REPEAT_START);
  const classed = near.find((entry) => entry.classy && entry.count >= 2);
  const lowest = classed || near.find((entry) => entry.count >= 2);
  if (!lowest) {
    return uniqueOf(clicked);
  }
  let item = lowest;
  for (const entry of chain) {
    if (entry.count === lowest.count) {
      item = entry;
    }
  }
  return {element: item.element, selector: item.selector, count: lowest.count};
}
function ownText(element) {
  const nodes = element.childNodes;
  const limit = Math.min(nodes.length, MAX_CHILD_NODES);
  for (let index = 0; index < limit; index += 1) {
    if (nodes[index].nodeType === 3 && nodes[index].textContent.trim()) {
      return true;
    }
  }
  return false;
}
function snakeOf(name) {
  let snake = name.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase();
  snake = snake.replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  if (/^[0-9]/.test(snake)) {
    snake = "field_" + snake;
  }
  return snake.slice(0, MAX_NAME_CHARS).replace(/_+$/, "");
}
function fieldsOf(item) {
  const fields = [];
  const names = new Set();
  const add = (name, selector, attribute) => {
    if (!name || fields.length >= maxFields || names.has(name) || name === "page_url") {
      return;
    }
    names.add(name);
    fields.push({name: name, selector: selector, attribute: attribute});
  };
  add("text", ":scope", "");
  let title = null;
  for (const tag of HEADINGS) {
    title = item.querySelector(tag);
    if (title) {
      add("title", tag, "");
      break;
    }
  }
  let link = null;
  if (item.localName === "a" && item.hasAttribute("href")) {
    link = item;
    add("link", ":scope", "href");
  } else {
    link = item.querySelector("a[href]");
    if (link) {
      add("link", link === item.querySelector("a") ? "a" : "a[href]", "href");
    }
  }
  if (item.localName === "img") {
    add("image", ":scope", "src");
  } else if (item.querySelector("img")) {
    add("image", "img", "src");
  }
  const all = item.querySelectorAll("*");
  const limit = Math.min(all.length, MAX_SCANNED);
  for (let index = 0; index < limit && fields.length < maxFields; index += 1) {
    const element = all[index];
    const covered = (title && title.contains(element)) || (link && link.contains(element));
    const usable = Array.from(element.classList).filter((name) => CLASS_NAME.test(name));
    if (covered || usable.length === 0 || !TAG_NAME.test(element.localName)) {
      continue;
    }
    const last = usable[usable.length - 1];
    const selector = element.localName + "." + last;
    if (ownText(element) && item.querySelector(selector) === element) {
      add(snakeOf(last), selector, "");
    }
  }
  return fields;
}
function answerOf(clicked) {
  const found = itemOf(clicked);
  if (found === null) {
    return {selector: "", count: 0, fields: []};
  }
  const first = document.querySelector(found.selector) || found.element;
  return {selector: found.selector, count: found.count, fields: fieldsOf(first)};
}
function place() {
  if (isPage(pointed) || !pointed.isConnected) {
    box.style.display = "none";
    return;
  }
  const rect = pointed.getBoundingClientRect();
  Object.assign(box.style, {
    display: "block", top: rect.top + "px", left: rect.left + "px",
    width: rect.width + "px", height: rect.height + "px",
  });
}
function onMove(event) {
  pointed = event.target;
  place();
}
function stop(event) {
  event.preventDefault();
  event.stopPropagation();
  event.stopImmediatePropagation();
}
function teardown() {
  window.removeEventListener("mouseover", onMove, true);
  window.removeEventListener("mousemove", onMove, true);
  window.removeEventListener("scroll", place, true);
  window.removeEventListener("click", onClick, true);
  for (const name of BLOCKED) {
    window.removeEventListener(name, stop, true);
  }
  banner.remove();
  box.remove();
}
function onClick(event) {
  stop(event);
  const clicked = event.target;
  if (state.answer !== null || !(clicked instanceof Element) || isPage(clicked)) {
    return;
  }
  teardown();
  try {
    state.answer = answerOf(clicked);
  } catch (error) {
    state.answer = {selector: "", count: 0, fields: []};
  }
}
window.addEventListener("mouseover", onMove, true);
window.addEventListener("mousemove", onMove, true);
window.addEventListener("scroll", place, true);
window.addEventListener("click", onClick, true);
for (const name of BLOCKED) {
  window.addEventListener(name, stop, true);
}
const parent = document.body || document.documentElement;
parent.appendChild(box);
parent.appendChild(banner);
return true;
"""
# Arguments: the longest answer, in characters, the page may hand back, and
# PICK_STATE_KEY. Answers null when
# the page has not been armed (it was reloaded), {"waiting": true} while nothing is
# picked, and {"answer": <JSON text>} once something is; an answer that cannot be
# written as JSON, or is longer than allowed, is handed back as {"answer": ""}.
POLL_SCRIPT: Final[str] = """
const limit = arguments[0];
const state = window[Symbol.for(arguments[1])];
if (!state || typeof state !== "object") {
  return null;
}
const answer = state.answer;
if (answer === null || answer === undefined) {
  return {"waiting": true};
}
let text = "";
try {
  text = JSON.stringify(answer);
} catch (error) {
  text = "";
}
if (typeof text !== "string" || text.length > limit) {
  return {"answer": ""};
}
return {"answer": text};
"""
