// Offline unit tests for the sample rendering logic with a minimal in-memory DOM.
// No browser, storage or network. Pass a generated example HTML file as argv[2].
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const test = require("node:test");

const page = fs.readFileSync(process.argv[2], "utf8");
const program = page.match(/<script>([\s\S]*?)<\/script>/)[1];

class Element {
  constructor(tag) {
    this.tag = tag;
    this.attrs = {};
    this.textContent = "";
    this.children = [];
  }
  setAttribute(key, value) { this.attrs[key] = value; }
  append(...items) { this.children.push(...items); }
  prepend(...items) { this.children.unshift(...items); }
  replaceChildren(...items) { this.children = items; }
  text() { return this.textContent + this.children.map(x => x.text()).join(""); }
}
function render() {
  const ids = new Map([...page.matchAll(/ id="(\w+)"/g)].map(m => [m[1], new Element("container")]));
  const get = id => ids.get(id);
  const document = {getElementById: get, createElement: tag => new Element(tag)};
  vm.runInNewContext(program, { document }, {timeout: 2000});
  return get;
}

test("four stages and dependencies", () => {
  const get = render();
  assert.equal(get("records").children.length, 5);
  assert.match(get("scene").text(), /关上话筒/);
  const expected = [0, 1, 6, 1];
  expected.forEach((n, i) => {
    get("stages").children[i].onclick();
    assert.equal(get("number").text(), "待核 " + n + " 条");
    get("filter").children[1].onclick();
    assert.equal(get("records").children.filter(x => x.tag === "details").length, n);
  });
  assert.match(get("records").text(), /普通听众/);
});

test("views, chapter cutoffs and author-only correction", () => {
  const get = render();
  get("stages").children[3].onclick();
  assert.match(get("brief").text(), /消息来源待查/);
  get("view").children[0].onclick();
  assert.match(get("brief").text(), /两人同姓/);
  get("view").children[1].onclick();
  assert.doesNotMatch(get("brief").text(), /两人同姓/);
  assert.match(get("brief").text(), /阿棠/);
  get("cutoff").onchange({target: {value:"air-2"}});
  assert.doesNotMatch(get("brief").text(), /阿棠/);
  assert.equal(get("cutoff").children.length, 4);
});
