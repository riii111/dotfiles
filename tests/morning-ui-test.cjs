const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.attributes = {};
    this.value = "";
    this.textContent = "";
    this.open = false;
    this.disabled = false;
    this.classList = { toggle() {} };
    this.scrollTop = 0;
  }
  append(...items) {
    this.children.push(...items);
  }
  replaceChildren(...items) {
    this.children = items;
  }
  get childNodes() {
    return this.children;
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getBoundingClientRect() { return {left: 10, right: 110, top: 20, bottom: 120}; }
  addEventListener() {}
  contains() { return false; }
  querySelectorAll() {
    return [];
  }
  showModal() {
    this.open = true;
  }
  close() {
    this.open = false;
  }
}

const elements = new Map();
const document = {
  activeElement: null,
  addEventListener() {},
  documentElement: { style: {} },
  querySelector(selector) {
    if (!elements.has(selector)) elements.set(selector, new Element("div"));
    return elements.get(selector);
  },
  createElement: (tag) => new Element(tag),
  createElementNS: (_namespace, tag) => new Element(tag),
  createTextNode: (text) => ({ textContent: text }),
  createDocumentFragment: () => new Element("fragment"),
};
const response = (value) => ({
  ok: true,
  json: async () => structuredClone(value),
});
const emptyState = () => ({
  items: [],
  drafts: {},
  consultations: [],
  team: [],
  excluded: [],
  teamSelected: [],
  dismissedQuestions: {},
  refreshing: false,
});
let fetchImpl = async (path) => response(path === "state" ? emptyState() : {});
const context = vm.createContext({
  document,
  fetch: (...args) => fetchImpl(...args),
  navigator: {},
  crypto: {
    randomUUID: (() => {
      let id = 0;
      return () => "id-" + ++id;
    })(),
  },
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => {},
  matchMedia: () => ({ matches: false }),
  console,
  Date,
  URL,
  JSON,
  Map,
  Set,
});
const html = fs.readFileSync(process.argv[2], "utf8");
let script = html.split("<script>")[1].split("</script>")[0];
script = script.replace("    load();\n    setInterval(load, 2000);", "");
vm.runInContext(
  script +
    "\nglobalThis.probe = { setState: (value) => { state = value; lastState = ''; }, getState: () => state, saveDraft, flushDraft, draft, load, done, team, column, priorityStatus, repository, render, closeDetail, isShowingDetail: () => showingDetail, select: (key) => { selected = key; showingDetail = true; }, selection: () => selected };",
  context,
);
const probe = context.probe;

function find(root, predicate) {
  if (predicate(root)) return root;
  for (const child of root.children || []) {
    const match = find(child, predicate);
    if (match) return match;
  }
}
const tick = () => new Promise((resolve) => setImmediate(resolve));

async function testDraftSurvivesOldFetch() {
  probe.setState(emptyState());
  let resolveOld;
  fetchImpl = (path) =>
    path === "state"
      ? new Promise((resolve) => {
          resolveOld = resolve;
        })
      : Promise.resolve(response({}));
  const pending = probe.load();
  probe.saveDraft("a", "saved text", "質問");
  await probe.flushDraft("a");
  assert.equal(probe.draft("a").body, "saved text");
  resolveOld(response(emptyState()));
  await pending;
  assert.equal(probe.draft("a").body, "saved text");
  probe.saveDraft("a", probe.draft("a").body + " plus", "質問");
  assert.equal(probe.draft("a").body, "saved text plus");
}

async function testTeamSelectionAndRetry() {
  const state = emptyState();
  state.items = [
    { key: "a", group: "excluded", title: "A", summary: "A" },
    { key: "b", group: "visible", title: "B", summary: "B" },
  ];
  state.excluded = ["excluded"];
  state.teamSelected = ["a"];
  probe.setState(state);
  const calls = [];
  let rejectFirst;
  fetchImpl = (path, options) => {
    if (path === "state") return Promise.resolve(response(state));
    const payload = JSON.parse(options.body);
    calls.push({ path, payload });
    if (path === "team" && !rejectFirst) {
      rejectFirst = true;
      return Promise.reject(new Error("lost response"));
    }
    if (path === "team")
      return Promise.resolve(response({ id: payload.id, waiting: 1 }));
    return Promise.resolve(response({}));
  };
  probe.team();
  const modal = elements.get("#modal");
  const inputs = [];
  function collect(el) {
    if (el.tagName === "INPUT") inputs.push(el);
    for (const child of el.children || []) collect(child);
  }
  collect(modal);
  assert.equal(inputs.length, 1);
  inputs[0].checked = true;
  inputs[0].onchange();
  const area = find(modal, (e) => e.tagName === "TEXTAREA");
  area.value = "team question";
  area.oninput();
  const submit = find(
    modal,
    (e) => e.tagName === "BUTTON" && e.textContent === "相談を保存",
  );
  await submit.onclick();
  await submit.onclick();
  const submitted = calls.filter((call) => call.path === "team");
  assert.equal(submitted.length, 2);
  assert.equal(submitted[0].payload.id, submitted[1].payload.id);
  assert.deepEqual(submitted[0].payload.items, ["b"]);

  probe.setState(state);
  probe.team();
  const modal2 = elements.get("#modal");
  const input2 = find(modal2, (e) => e.tagName === "TEXTAREA");
  input2.value = "second question";
  input2.oninput();
  const box = find(modal2, (e) => e.tagName === "INPUT");
  box.checked = true;
  box.onchange();
  const button = find(
    modal2,
    (e) => e.tagName === "BUTTON" && e.textContent === "相談を保存",
  );
  let release;
  fetchImpl = (path, options) => {
    if (path === "team") {
      calls.push({ path, payload: JSON.parse(options.body) });
      return new Promise((resolve) => {
        release = resolve;
      });
    }
    return Promise.resolve(response(path === "state" ? state : {}));
  };
  const before = calls.filter((call) => call.path === "team").length;
  const first = button.onclick();
  const second = button.onclick();
  await tick();
  assert.equal(calls.filter((call) => call.path === "team").length, before + 1);
  release(response({ id: "confirmed", waiting: 1 }));
  await Promise.all([first, second]);
}

function testPrGraphShowsCurrentEdgesAndStaleStages() {
  const state = emptyState(), first = "https://github.com/example/repo/pull/1", second = "https://github.com/example/repo/pull/2";
  const branches = (baseName, headName) => ({baseRepository: "example/repo", headRepository: "example/repo", baseName, headName});
  state.items = [{key: "one", group: "visible", title: "案件", observation: {prUrl: first}}];
  state.prGraph = [
    {url: first, title: "First PR", snapshot: {head: "a", base: "x", state: "OPEN", ci: "必須CI通過", merge: "CLEAN"}, branches: branches("main", "shared")},
    {url: second, title: "Second PR", dependsOn: [first], stage: {head: "old", label: "反映済み"}, snapshot: {head: "b", base: "a", state: "OPEN", ci: "CI失敗"}, branches: branches("shared", "child")},
  ];
  probe.setState(state);
  probe.render();
  elements.get("#pr-graph").onclick();
  const modal = elements.get("#modal");
  modal.onclick({target: modal, clientX: 50, clientY: 50});
  assert.equal(modal.open, true);
  modal.onclick({target: modal, clientX: 5, clientY: 50});
  assert.equal(modal.open, false);
  elements.get("#pr-graph").onclick();
  modal.onkeydown({key: "Escape", preventDefault() {}, stopPropagation() {}});
  assert.equal(modal.open, false);
  elements.get("#pr-graph").onclick();
  find(modal, e => e.tagName === "BUTTON" && e.textContent === "閉じる").onclick();
  assert.equal(modal.open, false);
  elements.get("#pr-graph").onclick();
  const wires = find(modal, e => e.tagName === "SVG");
  assert.equal(wires.children.length, 4);
  find(modal, e => e.textContent === "Second PR" && e.tagName === "BUTTON").onclick();
  assert.ok(find(modal, e => e.textContent.includes("CIの修正待ち")));
  assert.ok(find(modal, e => e.textContent.includes("対象版が変わったため未確認")));
  assert.ok(find(modal, e => e.textContent === "親: PR #1"));
  find(modal, e => e.textContent === "First PR" && e.tagName === "BUTTON").onclick();
  assert.ok(find(modal, e => e.textContent === "#2 Second PR（子ブランチ・作業依存）"));
  find(modal, e => e.textContent === "#2 Second PR（子ブランチ・作業依存）").onclick();
  assert.ok(find(modal, e => e.textContent === "親: PR #1"));
  state.prGraph[1].snapshot.merge = "BLOCKED";
  probe.render();
  assert.ok(find(modal, e => e.textContent.includes("GitHubのマージ条件を確認")));
  state.prGraph[1].snapshot.merge = "UNKNOWN";
  probe.render();
  assert.ok(find(modal, e => e.textContent.includes("マージ可否を確認")));
  state.prGraph[1].branches.baseRepository = "other/repo";
  probe.render();
  assert.equal(find(modal, e => e.tagName === "SVG").children.length, 2);
  assert.equal(find(modal, e => e.textContent === "親: PR #1"), undefined);
  find(modal, e => e.textContent === "First PR" && e.tagName === "BUTTON").onclick();
  find(modal, e => e.textContent === "案件詳細: 案件").onclick();
  assert.equal(probe.selection(), "one");
  assert.equal(probe.isShowingDetail(), true);
}

function testPrGraphAvoidsIntermediateCardsAndShowsCiUncertainty() {
  const state = emptyState(), url = n => `https://github.com/example/repo/pull/${n}`;
  const branches = (baseName, headName) => ({baseRepository:"example/repo", headRepository:"example/repo", baseName, headName});
  state.prGraph = [
    {url:url(1), title:"One", snapshot:{state:"OPEN", head:"a", base:"x", merge:"CLEAN", ci:"CI未取得"}, branches:branches("main", "a")},
    {url:url(2), title:"Two", snapshot:{state:"OPEN", head:"b", base:"a", merge:"CLEAN", ci:"CIキャンセル"}, branches:branches("a", "b")},
    {url:url(3), title:"Three", dependsOn:[url(1)], snapshot:{state:"OPEN", head:"c", base:"b", merge:"CLEAN", ci:"CI実行中"}, branches:branches("b", "c")},
  ];
  probe.setState(state);
  probe.render();
  elements.get("#pr-graph").onclick();
  const modal = elements.get("#modal");
  function assertDependencyAvoids(cardTitle) {
    const wires = find(modal, e => e.tagName === "SVG");
    const dependency = wires.children.find(e => e.attributes.class === "graph-wire dependency");
    const card = find(modal, e => e.className?.includes("graph-card") && find(e, child => child.textContent === cardTitle));
    const left = parseInt(card.style.left, 10), top = parseInt(card.style.top, 10);
    const points = [...dependency.attributes.d.matchAll(/[ML] ([\d.]+) ([\d.]+)/g)].map(m => [Number(m[1]), Number(m[2])]);
    assert.ok(points.length > 2);
    for (let i = 1; i < points.length; i++) {
      const [x1, y1] = points[i - 1], [x2, y2] = points[i];
      const crosses = x1 === x2
        ? x1 > left && x1 < left + 240 && Math.max(y1, y2) > top && Math.min(y1, y2) < top + 154
        : y1 > top && y1 < top + 154 && Math.max(x1, x2) > left && Math.min(x1, x2) < left + 240;
      assert.equal(crosses, false, "dependency must avoid " + cardTitle);
    }
  }
  assertDependencyAvoids("Two");
  assert.ok(find(modal, e => e.textContent.includes("CI未取得")));
  assert.ok(find(modal, e => e.textContent.includes("CIキャンセル")));
  assert.ok(find(modal, e => e.textContent.includes("CI実行中")));
  state.prGraph[0].dependsOn = [url(3)];
  delete state.prGraph[2].dependsOn;
  probe.render();
  assertDependencyAvoids("Two");
  assertDependencyAvoids("Three");
}

function testColumnsAndRepository() {
  const state = emptyState();
  const item = {key: "a", group: "x", observation: {question: null, pr: {state: "OPEN", ci: "CI成功", merge: "CLEAN"}}};
  state.items = [item];
  probe.setState(state);
  assert.equal(probe.column(item), "ci");
  item.error = "unavailable";
  assert.equal(probe.column(item), "stopped");
  delete item.error;
  item.observation.worker = {status: "active"};
  assert.equal(probe.column(item), "work");
  state.consultations = [{item: "a", state: "unread"}];
  assert.equal(probe.column(item), "work");
  assert.equal(probe.repository("https://github.com/acme/app/pull/2"), "https://github.com/acme/app");
  assert.equal(probe.repository("https://github.com.evil.test/acme/app/pull/2"), null);
  delete item.observation.worker;
  item.observation.completion = "stopped";
  item.observation.review = {status: "waiting", stage: "独立レビュー中"};
  assert.equal(probe.column(item), "work");
  assert.equal(probe.priorityStatus(item)[0], "レビュー待ち");
  item.observation.review.status = "failed";
  assert.equal(probe.column(item), "stopped");
  item.observation.review = {};
  item.observation.draftPhase = "ci_pending";
  item.observation.pr.draft = true;
  assert.equal(probe.column(item), "ci");
  assert.equal(probe.priorityStatus(item)[0], "CI待ち");
  item.observation.draftPhase = null;
  item.observation.completion = "verified";
  assert.equal(probe.column(item), "done");
  item.observation.pr.ci = "CI失敗・必須CI通過";
  item.observation.pr.ciState = "success";
  assert.equal(probe.priorityStatus(item)[0], "完了");
}

function testFailedObservationAndExclusion() {
  const state = emptyState();
  const item = { key: "gh:acme/app#2", group: "x", title: "Task", error: "failed",
    observation: {workerError: "failed", pr: {state: "MERGED", url: "https://github.com/acme/app/pull/2", head: "a".repeat(40)}} };
  state.items = [item];
  probe.setState(state);
  assert.equal(probe.done(item), false);
  assert.equal(probe.column(item), "stopped");
  probe.select(item.key);
  probe.render();
  assert.equal(elements.get("#total").children[0].textContent, "残り 1件");
  state.excluded = ["x"];
  probe.render();
  assert.equal(probe.selection(), null);
  assert.equal(elements.get("#detail").children[0].textContent, "一覧から項目を選んでください。");
}

function testSixOutcomesAndSeparateSignals() {
  const state = emptyState();
  state.items = Array.from({length: 6}, (_, i) => ({key: String(i), group: "x", title: String(i), summary: "朝報時点で進行中", observation: {
    completion: i < 4 ? "verified" : "stopped", completionReason: "理由", question: i === 0 ? "設定を変更する" : null,
    questionKind: i === 0 ? "action" : null, worker: {thread: "w" + i, turnId: "t" + i, status: "idle"}
  }}));
  state.consultations = [{item: "1", state: "unread"}];
  probe.setState(state);
  assert.deepEqual(Array.from(state.items, item => probe.column(item)), ["self", "done", "done", "done", "stopped", "stopped"]);
  assert.equal(probe.priorityStatus(state.items[0])[0], "操作依頼");
  state.items[0].observation.questionKind = "decision";
  assert.equal(probe.priorityStatus(state.items[0])[0], "判断待ち");
  state.items[1].error = "取得失敗";
  assert.equal(probe.column(state.items[1]), "stopped");
  state.items[4].observation.pr = {state: "OPEN", ci: "CI失敗", merge: "DIRTY", url: "https://github.com/acme/app/pull/2", head: "a".repeat(40)};
  assert.equal(probe.column(state.items[4]), "stopped");
  assert.equal(probe.priorityStatus(state.items[4])[0], "停止");
}

async function testSeparateQuestionsAndCoordinatorClaim() {
  const state = emptyState();
  const item = {key: "combined", group: "x", title: "Combined", observation: {question: null, completion: "stopped", worker: {thread: "w", turnId: "t", status: "idle", sendable: true}}};
  state.items = [item];
  const row = (id, kind, recipient, text) => ({item: item.key, worker: "w", turn: "t", id, state: "open", pending: null, draft: {}, data: {id, kind, recipient, text, reason: "理由", options: kind === "decision" ? [{text: "変更する", recommended: true}] : [], notify: true}});
  state.questions = [row("decision", "decision", "person", "変更する？"), row("action", "action", "person", "ログインする"), row("review", "decision", "coordinator", "基点を選ぶ")];
  probe.setState(state); probe.select(item.key); probe.render();
  assert.equal(probe.column(item), "self");
  const detail = elements.get("#detail");
  assert.ok(find(detail, e => e.textContent === "変更する？"));
  assert.ok(find(detail, e => e.textContent === "ログインする"));
  assert.equal(find(detail, e => e.textContent === "基点を選ぶ"), undefined);
  assert.ok(find(detail, e => e.textContent === "担当に回答する"));
  assert.ok(find(detail, e => e.textContent === "対応した"));
  assert.equal(elements.get("#total").children[1].textContent.includes("対応待ち 1件"), true);
  const calls = [];
  fetchImpl = async (path, options) => {
    if (path === "state") return response(state);
    calls.push({path, body: JSON.parse(options.body)});
    return response({});
  };
  const input = find(detail, e => e.type === "radio" && e.value === "変更する");
  input.onchange();
  const area = find(detail, e => e.tagName === "TEXTAREA" && e.placeholder === "自由入力");
  area.value = "別の方法";
  area.oninput();
  assert.equal(find(detail, e => e.type === "radio" && e.value === "__other__").checked, true);
  await find(detail, e => e.textContent === "担当に回答する").onclick();
  const answer = calls.find(call => call.path === "question-answer");
  assert.equal(answer.body.choice, "__other__");
  assert.equal(answer.body.other, "別の方法");
  assert.equal(answer.body.turn, "t");
  assert.equal(answer.body.questionId, "decision");
  state.questions[0].state = "completed";
  state.questions[1].state = "completed";
  state.questions[2].state = "claimed";
  probe.setState(state);
  assert.equal(probe.column(item), "work");
  state.questions[1].state = "open";
  assert.equal(probe.column(item), "self");
  fetchImpl = async (path) => response(path === "state" ? emptyState() : {});
}

function testUnsendableWorkerAllowsLocalActionAndIgnoresHiddenOptionValue() {
  const state = emptyState(), item = {key: "local-action", group: "x", title: "Local", observation: {question: null, worker: {thread: "w", turnId: "t", status: "idle", sendable: false}}};
  state.items = [item];
  state.questions = [{item: item.key, worker: "w", turn: "t", id: "q", state: "open", pending: null, draft: {}, data: {kind: "action", recipient: "person", text: "再ログイン", options: [], notify: false}}];
  probe.setState(state); probe.select(item.key); probe.render();
  let detail = elements.get("#detail");
  assert.equal(find(detail, e => e.textContent === "対応した").disabled, false);
  state.questions[0].data = {kind: "decision", recipient: "person", text: "変更？", options: [{text: "保留する", kind: "hold", value: "変更する"}], notify: true};
  state.items[0].observation.worker.sendable = true;
  probe.setState(state); probe.render();
  detail = elements.get("#detail");
  assert.equal(find(detail, e => e.type === "radio" && e.value === "保留する").value, "保留する");
  assert.equal(find(detail, e => e.type === "radio" && e.value === "変更する"), undefined);
}

function testLegacyConsultationAndPreviousWorkerDoNotBlockCurrentWork() {
  const state = emptyState();
  const item = {key: "legacy", group: "x", title: "Legacy", observation: {question: "基点？", completion: "verified", worker: {thread: "w", turnId: "t", status: "idle"}}};
  state.items = [item];
  state.consultations = [{item: "legacy", worker: "w", turn: "t", decision: "基点？", state: "unread", created: 1, body: "相談", answer: "基点？"}];
  state.questions = [{item: "legacy", worker: "w", turn: "t", id: "legacy", state: "claimed", draft: {}, data: {text: "基点？", kind: "decision", recipient: "coordinator"}}];
  probe.setState(state); probe.select(item.key); probe.render();
  assert.equal(probe.column(item), "work");
  assert.ok(find(elements.get("#detail"), e => e.textContent === "未読の回答"));
  state.questions[0].state = "completed";
  assert.equal(probe.column(item), "done");
  state.questions[0].state = "open";
  item.observation.worker.turnId = "new-turn";
  assert.equal(probe.column(item), "self");
  item.observation.worker = {thread: "new-worker", turnId: "next", status: "idle"};
  item.observation.question = null;
  assert.equal(probe.column(item), "done");
  probe.render();
  assert.ok(find(elements.get("#detail"), e => e.textContent === "以前の担当に残る確認事項"));
  assert.equal(find(elements.get("#detail"), e => e.textContent === "担当に回答する"), undefined);
  assert.ok(find(elements.get("#detail"), e => e.textContent === "未読の回答"));
}

function testActionAndClosedConsultation() {
  const state = emptyState();
  const item = {key:"a", group:"x", title:"task", observation:{unassignedAction:"Appで起動結果を確認する", worker:{sendable:false}}};
  state.items = [item]; probe.setState(state);
  assert.equal(probe.column(item), "self");
  assert.equal(probe.priorityStatus(item)[0], "操作依頼");
  state.dismissedQuestions.a = {question:"Appで起動結果を確認する", worker:null, turn:null};
  assert.equal(probe.column(item), "stopped");
  item.observation = {question:"方針を選ぶ", questionKind:"decision", completion:"verified", worker:{thread:"w", turnId:"t", status:"idle"}};
  state.consultations = [{item:"a", worker:"w", turn:"t", decision:"方針を選ぶ", state:"closed"}];
  assert.equal(probe.column(item), "done");
  item.observation.worker.turnId = "different-turn";
  assert.equal(probe.column(item), "self");
  item.observation.question = null;
  item.observation.completion = "stopped";
  item.observation.pr = {state:"MERGED"};
  assert.equal(probe.column(item), "done");
  assert.equal(probe.done(item), true);
}

function testComparisonLinks() {
  const state = emptyState();
  const item = {key: "a", group: "x", title: "Task", observation: {pr: {
    url: "https://github.com/acme/app/pull/2", head: "b".repeat(40), state: "OPEN"
  }}};
  state.items = [item];
  const request = {item: "a", id: "r", pr: "https://github.com/acme/app/pull/3", head: "a".repeat(40), created: 1};
  state.consultations = [request];
  probe.setState(state);
  probe.select(item.key);
  probe.render();
  const compare = () => find(elements.get("#detail"), (e) => e.textContent === "依頼後の変更を見る ↗");
  assert.equal(compare(), undefined);
  request.pr = item.observation.pr.url;
  probe.render();
  assert.equal(compare().href, "https://github.com/acme/app/compare/" + "a".repeat(40) + ".." + "b".repeat(40));
}

function testLinksAndHandoff() {
  const state = emptyState();
  const item = {key: "gh:example/repo#1", group: "x", title: "Task", observation: {
    prUrl: "https://github.com/example/repo/pull/7", question: null,
    worker: {thread: "w", turnId: "t", status: "idle", report: "[関連](https://github.com/example/repo/issues/2) https://github.com.evil.test/x"},
    handoff: {state: "sent"}
  }};
  state.items = [item]; probe.setState(state);
  assert.equal(probe.column(item), "work");
  probe.select(item.key); probe.render();
  const board = elements.get("#board"), detail = elements.get("#detail");
  assert.equal(find(board, e => e.textContent === "PR #7 ↗").href, item.observation.prUrl);
  assert.equal(find(board, e => e.textContent === "Issue #1 ↗"), undefined);
  assert.equal(find(detail, e => e.textContent === "Issue #1 ↗").href, "https://github.com/example/repo/issues/1");
  assert.equal(find(detail, e => e.textContent === "関連").href, "https://github.com/example/repo/issues/2");
  assert.equal(find(detail, e => e.href && e.href.includes("evil.test")), undefined);
  delete item.observation.prUrl;
  item.observation.prRequired = true;
  item.observation.completionReason = "コミットの到達を照合できません";
  probe.render();
  assert.ok(find(board, e => e.textContent === "PR未作成"));
  assert.equal(find(board, e => e.textContent === item.observation.completionReason), undefined);
  assert.ok(find(detail, e => e.textContent === item.observation.completionReason));
  item.observation.prRequired = false;
  probe.render();
  assert.equal(find(board, e => e.textContent === "PR未作成"), undefined);
  item.observation.handoff = {state: "delivery_unknown", reason: "送達を確認して再開"};
  assert.equal(probe.column(item), "stopped");
}

function testCloseWhileEditing() {
  const state = emptyState();
  state.items = [{key: "editing", group: "x", title: "Task"}];
  probe.setState(state);
  probe.select("editing");
  probe.saveDraft("editing", "未送信の下書き", "相談");
  document.activeElement = new Element("textarea");
  const detail = elements.get("#detail");
  detail.contains = () => true;
  probe.closeDetail();
  assert.equal(probe.isShowingDetail(), false);
  assert.equal(probe.draft("editing").body, "未送信の下書き");
  assert.ok(find(detail, e => e.tagName === "TEXTAREA"));
  document.activeElement = null;
  detail.contains = () => false;
}

function testHiddenDoneCount() {
  const state = emptyState();
  state.items = [{key: "hidden-done", group: "x", title: "Done", observation: {completion: "verified", question: null}}];
  state.hideDone = true;
  probe.setState(state);
  probe.render();
  assert.equal(elements.get("#filters").children.length, 0);
  state.hideDone = false;
  probe.render();
  assert.equal(elements.get("#filters").children[0].children[1].textContent, "1");
}

function testCompletedResearch() {
  const state = emptyState();
  const item = {
    key: "research",
    group: "x",
    observation: { completion: "verified", question: null, pr: null },
  };
  state.items = [item];
  probe.setState(state);
  assert.equal(probe.done(item), true);
  state.consultations = [{ item: "research", state: "unread" }];
  assert.equal(probe.done(item), true);
}

function testDraftCardsShowLinksAndDistinctBlockingReasons() {
  const state = emptyState();
  const url = "https://github.com/example/repo/pull/23";
  const make = (key, completion, reason) => ({key, group: "x", title: key, observation: {
    question: null, completion, completionReason: reason,
    worker: {thread: "w-" + key, status: "idle"},
    pr: {url, state: "OPEN", draft: true, ci: "必須CI通過", merge: "CLEAN"},
  }});
  state.items = [make("draft-done", "verified", "到達を確認"), make("missing-proof", "unknown", "現行headの検証結果を確認できません"), make("unresolved", "unknown", "PRの指摘が未解決です")];
  probe.setState(state); probe.render();
  const board = elements.get("#board");
  assert.ok(find(board, e => e.textContent === "Draft"));
  assert.equal(find(board, e => e.textContent === "PR #23 ↗").href, url);
  assert.ok(find(board, e => e.textContent === "現行headの検証結果を確認できません"));
  assert.ok(find(board, e => e.textContent === "PRの指摘が未解決です"));
  probe.select("draft-done"); probe.render();
  const detail = elements.get("#detail");
  assert.ok(find(detail, e => e.textContent === "Draft"));
  assert.equal(find(detail, e => e.textContent === "PR #23 ↗").href, url);
}

async function testDetailAndFailedDraft() {
  const state = emptyState();
  const report = "## 結果\n- `test` 成功\n[根拠](https://github.com/example/repo/issues/1)";
  const item = {key: "detail", group: "x", title: "Task", observation: {
    question: "判断する？", worker: {thread: "worker", turnId: "turn", sendable: true, report},
    pr: {url: "https://github.com/example/repo/pull/1", head: "a".repeat(40)}
  }};
  state.items = [item];
  probe.setState(state); probe.select(item.key); probe.render();
  const detail = elements.get("#detail");
  assert.ok(find(detail, e => e.tagName === "PRE" && e.textContent === report));
  assert.equal(find(detail, e => e.textContent === "SHAをコピー"), undefined);
  assert.ok(find(detail, e => e.textContent === "差分を見る ↗"));
  assert.equal(find(detail, e => e.type === "checkbox"), undefined);
  fetchImpl = async () => ({ok: false, json: async () => ({error: "保存失敗"})});
  probe.saveDraft(item.key, "相談", "相談");
  await assert.rejects(probe.flushDraft(item.key));
  assert.ok(find(detail, e => e.textContent === "下書きを保存できませんでした"));
  probe.render();
  assert.ok(find(detail, e => e.textContent === "下書きを保存できませんでした"));
  item.observation.worker = {};
  probe.render();
  assert.equal(find(detail, e => e.type === "checkbox"), undefined);
  assert.ok(find(detail, e => e.textContent.includes("統括役が確認事項を振り分けます")));
  fetchImpl = async (path) => response(path === "state" ? emptyState() : {});
}

function testCompletedReportPreservesEvidence() {
  const state = emptyState();
  const sha = "a".repeat(40);
  const url = "https://github.com/example/repo/commit/" + sha;
  const report = `完了しました。\n- 変更: 入力を検証\n- 検証: 対象テスト失敗、再実行待ち\n- 残る制約: 本番未確認\n- commit: ${sha}\n- ${url}\n作業ツリーの後片付けをしました。`;
  state.items = [{key: "complete", group: "x", title: "Task", observation: {
    question: null, completion: "verified", testEvidence: "静的解析成功",
    worker: {thread: "w", turnId: "t", status: "idle", report}
  }}];
  probe.setState(state); probe.select("complete"); probe.render();
  const detail = elements.get("#detail");
  assert.ok(find(detail, e => e.textContent === "検証: 静的解析成功"));
  assert.ok(find(detail, e => e.textContent.includes("対象テスト失敗、再実行待ち")));
  assert.ok(find(detail, e => e.textContent.includes("残る制約: 本番未確認")));
  assert.ok(find(detail, e => e.textContent.includes(sha.slice(0, 12)) && !e.textContent.includes(sha)));
  assert.ok(find(detail, e => e.href === url));
  assert.ok(find(detail, e => e.tagName === "PRE" && e.textContent === report));
  assert.equal(find(detail, e => e.tagName === "SUMMARY" && e.textContent === "担当の報告"), undefined);
}

async function testStaleDetailsAndDraftAfterSend() {
  const state = emptyState();
  const checked = "2026-12-22T05:30:00Z", ciChecked = "2026-12-22T04:15:00Z", reviewChecked = "2026-12-22T03:10:00Z";
  const item = {key: "stale", group: "x", title: "Stale", error: "更新失敗", observation: {
    question: "判断する？", completion: "stopped", completionReason: "権限不足",
    prError: "PR取得失敗", reviewError: "レビュー取得失敗", reviewChecked, review: {stage: "LGTM"},
    worker: {thread: "w", turnId: "t", status: "idle", sendable: true},
    pr: {url: "https://github.com/example/repo/pull/1", head: "a".repeat(40), state: "MERGED", ci: "CI成功", checked, ciChecked}
  }};
  state.items = [item];
  state.dismissedQuestions.stale = {question: "判断する？", worker: "w", turn: "t"};
  probe.setState(state); probe.select(item.key); probe.render();
  const detail = elements.get("#detail");
  const body = find(detail, e => e.className === "body");
  const texts = body.children.map(e => e.textContent);
  const reasonIndex = texts.indexOf("権限不足");
  const guidanceIndex = texts.indexOf("再開に必要な操作が分からない場合は統括役に相談してください。");
  const editorIndex = body.children.findIndex(e => find(e, child => child.textContent === "担当との相談"));
  assert.ok(reasonIndex >= 0 && guidanceIndex > reasonIndex && editorIndex > guidanceIndex);
  const status = find(detail, e => e.textContent.includes("時点のPRの状態"));
  assert.ok(status.textContent.includes("時点のCI結果") && status.textContent.includes("時点のレビュー"));
  delete item.observation.prError;
  item.observation.pr.ciStale = true;
  probe.render();
  assert.ok(find(detail, e => e.textContent.includes("時点のCI結果")));
  assert.equal(find(detail, e => e.textContent.includes("時点のPRの状態")), undefined);
  fetchImpl = async (path, options) => {
    if (path === "state") return response(state);
    const payload = JSON.parse(options.body);
    if (path === "draft") state.drafts[payload.item] = {body: payload.body, mode: payload.mode};
    if (path === "send") delete state.drafts[payload.item];
    return response({});
  };
  const area = find(detail, e => e.tagName === "TEXTAREA");
  area.value = "架空の相談"; area.oninput();
  await find(detail, e => e.tagName === "BUTTON" && e.textContent === "送る").onclick();
  assert.equal(find(detail, e => e.textContent === "下書きを保存しました"), undefined);
  assert.equal(find(detail, e => e.tagName === "TEXTAREA").value, "");
  probe.saveDraft(item.key, "", "相談");
  fetchImpl = async () => ({ok: false, json: async () => ({error: "保存失敗"})});
  await assert.rejects(probe.flushDraft(item.key));
  probe.render();
  assert.ok(find(detail, e => e.textContent === "下書きを保存できませんでした"));
}

function testStaleWorkerWithoutReport() {
  const state = emptyState();
  state.items = [{key: "worker-stale", group: "x", title: "Task", error: "担当を取得できません", observation: {
    question: null, workerError: "担当を取得できません", workerChecked: "2026-12-22T05:30:00Z",
    worker: {thread: "w", status: "active"}
  }}];
  probe.setState(state); probe.select("worker-stale"); probe.render();
  assert.ok(find(elements.get("#detail"), e => e.textContent.includes("時点の担当の状態: 担当が対応中")));
}

(async () => {
  await testDraftSurvivesOldFetch();
  await testTeamSelectionAndRetry();
  testCompletedResearch();
  testDraftCardsShowLinksAndDistinctBlockingReasons();
  testColumnsAndRepository();
  testPrGraphShowsCurrentEdgesAndStaleStages();
  testPrGraphAvoidsIntermediateCardsAndShowsCiUncertainty();
  testSixOutcomesAndSeparateSignals();
  await testSeparateQuestionsAndCoordinatorClaim();
  testUnsendableWorkerAllowsLocalActionAndIgnoresHiddenOptionValue();
  testLegacyConsultationAndPreviousWorkerDoNotBlockCurrentWork();
  testActionAndClosedConsultation();
  testFailedObservationAndExclusion();
  testComparisonLinks();
  testLinksAndHandoff();
  testCloseWhileEditing();
  testHiddenDoneCount();
  await testDetailAndFailedDraft();
  testCompletedReportPreservesEvidence();
  await testStaleDetailsAndDraftAfterSend();
  testStaleWorkerWithoutReport();
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
