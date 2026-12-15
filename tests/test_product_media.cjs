const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "..", "index.html"), "utf8");
const viewerCode = html.slice(
  html.indexOf('var pmodal=document.getElementById("pmodal")'),
  html.indexOf("function openProduct(")
);
const closeProductCode = html.slice(
  html.indexOf("function closeProduct("),
  html.indexOf('grid.addEventListener("click"')
);
const markupCode = html.slice(
  html.indexOf("function productMediaMarkup("),
  html.indexOf('var pmodal=document.getElementById("pmodal")')
);

test("inline videos use the custom toggle instead of native controls", () => {
  const context = vm.createContext({});
  vm.runInContext(markupCode, context);
  const markup = context.productMediaMarkup(
    [{ type: "video", src: "example.mp4" }],
    { n: "Product", b: "#fff" }
  );
  const videoTag = markup.match(/<video\b[^>]*>/)[0];
  assert.doesNotMatch(videoTag, /\bcontrols\b/);
  assert.match(markup, /<button class='video-toggle'/);
});

function video() {
  return {
    tagName: "VIDEO",
    currentSrc: "example.mp4",
    muted: false,
    paused: false,
    pause() { this.paused = true; },
    getAttribute() { return "Product video"; }
  };
}

function setup() {
  const background = [video(), video()];
  const content = {
    children: [],
    querySelectorAll() { return this.children.filter(item => item.tagName === "VIDEO"); },
    set textContent(value) {
      assert.ok(this.children.every(item => item.tagName !== "VIDEO" || item.paused),
        "Pause videos before removing them");
      this.children = [];
    },
    appendChild(item) { this.children.push(item); }
  };
  const elements = {
    pdetails: { querySelectorAll() { return background; } },
    lightboxContent: content
  };
  for (const id of ["pmodal", "lightbox", "lprev", "lnext", "lclose"]) {
    elements[id] = { classList: { add() {}, remove() {} }, focus() {} };
  }
  const context = vm.createContext({
    document: {
      body: { style: {} },
      getElementById(id) { return elements[id]; },
      querySelectorAll() { return background; },
      createElement(tag) {
        return tag === "video"
          ? { ...video(), paused: true, setAttribute() {} }
          : {};
      }
    }
  });
  vm.runInContext(viewerCode + closeProductCode, context);
  return { context, background, content };
}

test("opening expanded media pauses every background video", () => {
  const { context, background, content } = setup();
  context.openMedia(background[0]);
  assert.ok(background.every(item => item.paused));
  assert.equal(content.children.length, 1);
  assert.equal(content.children[0].controls, true);
  content.children[0].paused = false;
  assert.equal(background[0].paused, true);
});

test("gallery navigation and closing pause the outgoing expanded video", () => {
  const { context, background, content } = setup();
  context.openMedia(background[0]);
  const outgoing = content.children[0];
  outgoing.paused = false;
  context.moveLightbox(1);
  assert.equal(outgoing.paused, true);
  const current = content.children[0];
  current.paused = false;
  context.closeMedia();
  assert.equal(current.paused, true);
  assert.equal(content.children.length, 0);
  assert.ok(background.every(item => item.paused));
});

test("closing product details pauses its videos", () => {
  const { context, background } = setup();
  context.closeProduct();
  assert.ok(background.every(item => item.paused));
});
