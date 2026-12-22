
    "use strict";
    const $ = (s) => document.querySelector(s);
    const node = (tag, text, cls) => {
      const e = document.createElement(tag);
      if (text !== undefined) e.textContent = text;
      if (cls) e.className = cls;
      return e;
    };
    const button = (label, action, cls = "secondary") => {
      const e = node("button", label, cls);
      e.type = "button";
      e.onclick = action;
      return e;
    };
    async function api(path, data) {
      const options =
        data === undefined
          ? {}
          : {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(data),
            };
      const r = await fetch(path, options);
      let body;
      try {
        body = await r.json();
      } catch {
        throw Error("画面との通信に失敗しました");
      }
      if (!r.ok) throw Error(body.error || "処理できませんでした");
      return body;
    }
    let state = {
        items: [],
        drafts: {},
        consultations: [],
        team: [],
        excluded: [],
        refreshing: false,
      },
      selected = null,
      showingDetail = false,
      activeColumn = "self";
    const closedReports = new Set(),
      columnScroll = new Map(),
      detailPositions = new Map(),
      sending = new Set(),
      dirty = new Map(),
      timers = new Map(),
      chains = new Map(),
      draftNotices = new Map(),
      draftMessages = new Map(),
      savedDrafts = new Map();
    const questionDrafts = new Map(), questionSaves = new Map();
    let lastStamp = "",
      theme = "",
      lastState = "",
      saveVersion = 0,
      loadVersion = 0,
      appliedLoad = 0,
      interacting = false;
    function notify(error) {
      $("#failure").textContent = error?.message || String(error || "");
    }
    async function post(path, data) {
      try {
        notify("");
        return await api(path, data);
      } catch (e) {
        notify(e);
        throw e;
      }
    }
    function draft(item) {
      return (
        dirty.get(item) || state.drafts[item] || { body: "", mode: "質問" }
      );
    }
    function saveDraft(item, body, mode) {
      dirty.set(item, { body, mode });
      setDraftMessage(item, body ? "下書きを保存中" : "");
      clearTimeout(timers.get(item));
      timers.set(
        item,
        setTimeout(() => flushDraft(item).catch(() => {}), 350),
      );
    }
    function setDraftMessage(item, message) {
      const { body, mode } = draft(item);
      draftMessages.set(item, { message, body, mode });
      draftNotices.get(item)?.(message);
    }
    async function flushDraft(item) {
      clearTimeout(timers.get(item));
      const wanted = dirty.get(item);
      if (!wanted) return;
      const previous = chains.get(item) || Promise.resolve();
      const next = previous
        .catch(() => {})
        .then(() => post("draft", { item, ...wanted }));
      chains.set(item, next);
      try {
        await next;
      } catch (error) {
        if (dirty.get(item) === wanted) setDraftMessage(item, "下書きを保存できませんでした");
        throw error;
      }
      if (dirty.get(item) === wanted) {
        dirty.delete(item);
        state.drafts[item] = wanted;
        savedDrafts.set(item, { value: wanted, version: ++saveVersion });
        setDraftMessage(item, wanted.body ? "下書きを保存しました" : "");
        lastState = "";
      }
    }
    const requests = (item) =>
      state.consultations.filter((r) => r.item === item.key);
    const unread = (item) => requests(item).some((r) => r.state === "unread");
    const questionText = (item) => {
      const obs = item.observation || {}, worker = obs.worker || {};
      const q = obs.unassignedAction || (Object.hasOwn(obs, "question") ? obs.question :
        (item.workerThread && item.workerThread === worker.thread && item.workerTurn && item.workerTurn === worker.turnId ? item.question : null));
      if (!q) return null;
      if (requests(item).some((r) => r.worker === worker.thread && r.turn === worker.turnId && r.decision === q)) return null;
      return q;
    };
    const allQuestionRows = (item) => (state.questions || []).filter(q => q.item === item.key);
    const confirmedWorker = (item) => !item.observation?.workerError && item.observation?.worker?.thread || null;
    const questionRows = (item) => allQuestionRows(item).filter(q => !confirmedWorker(item) || q.worker === confirmedWorker(item));
    const previousQuestions = (item) => confirmedWorker(item) ? allQuestionRows(item).filter(q => q.worker !== confirmedWorker(item) && q.state !== "completed") : [];
    const openDecisions = (item) => requests(item).filter(r => r.decision && r.state !== "closed" && (!confirmedWorker(item) || r.worker === confirmedWorker(item)) && !questionRows(item).some(q => q.id === "legacy" && q.worker === r.worker && q.turn === r.turn));
    const openQuestions = (item) => questionRows(item).filter(q => q.state === "open");
    const reportQuestion = (item) => {
      const q = questionText(item), dismissed = state.dismissedQuestions?.[item.key], worker = item.observation?.worker || {};
      if (!q) return false;
      if (typeof dismissed === "string") return !(item.workerThread === worker.thread && item.workerTurn && item.workerTurn === worker.turnId && dismissed === q);
      return !(dismissed?.question === q && dismissed?.worker === (worker.thread || null) && dismissed?.turn === (worker.turnId || null));
    };
    const waiting = (item) =>
      openQuestions(item).length > 0 ||
      (!questionRows(item).length && reportQuestion(item)) ||
      openDecisions(item).length > 0;
    const active = (item) =>
      ["active", "inProgress"].includes(item.observation?.worker?.status);
    const hasSuccessor = (item) =>
      state.items.some(
        (i) =>
          !state.excluded.includes(i.group) &&
          i.dependencies?.includes(item.key) &&
          i.observation?.pr?.state !== "MERGED",
      );
    const questionKnown = (item) => Object.hasOwn(item.observation || {}, "question") ||
      questionRows(item).length > 0 ||
      !!(item.workerThread && item.workerThread === item.observation?.worker?.thread && item.workerTurn && item.workerTurn === item.observation?.worker?.turnId);
    const done = (item) =>
      questionKnown(item) && !item.error && !item.observation?.workerError && !item.observation?.reviewError &&
      (item.observation?.pr?.state === "MERGED" || item.observation?.completion === "verified") &&
      !waiting(item) && !questionRows(item).some(q => q.state === "claimed") && !active(item);
    function status(item) {
      const obs = item.observation || {},
        p = obs.pr,
        w = obs.worker || {};
      let parts = [];
      if (p) {
        const prParts = [];
        if (p.state === "MERGED") prParts.push("マージ済み");
        else if (p.state === "CLOSED") prParts.push("クローズ");
        else if (p.draft) prParts.push("Draft PR");
        if (p.merge === "DIRTY") prParts.push("競合");
        if (prParts.length) parts.push((obs.prError ? staleLabel("PRの状態", p.checked) : "") + prParts.join(" · "));
        if (p.ci) parts.push((p.ciStale || obs.prError ? staleLabel("CI結果", p.ciChecked) : "") + p.ci);
      } else if (obs.prRequired && !obs.prUrl) parts.push("PR未作成");
      if (w.status === "active" || w.status === "inProgress")
        parts.push((obs.workerError ? staleLabel("担当の状態", obs.workerChecked) : "") + "担当が対応中");
      if (requests(item).some((r) => ["reserved", "unknown"].includes(r.state))) parts.push("相談の送達を確認中");
      else if (requests(item).some((r) => r.state === "sent")) parts.push("相談の回答待ち");
      if (obs.review?.stage)
        parts.push((obs.reviewError ? staleLabel("レビュー", obs.reviewChecked) : "") + obs.review.stage);
      return parts.join(" · ");
    }
    function staleLabel(name, checked) {
      return checked ? shortTime(checked) + "時点の" + name + ": " : "前回確認の" + name + "（時刻不明）: ";
    }
    function priorityStatus(item) {
      const requested = openDecisions(item)[0];
      const kind = openQuestions(item).find(q => q.data.recipient === "person")?.data.kind || (requested ? requested.decisionKind : (item.observation?.unassignedAction ? "action" : item.observation?.questionKind || item.questionKind));
      const selfLabel = openQuestions(item).length && !openQuestions(item).some(q => q.data.recipient === "person") ? "振り分け待ち" : kind === "decision" ? "判断待ち" : kind === "action" ? "操作依頼" : "確認事項";
      const pull = item.observation?.pr;
      if (!["self", "stopped"].includes(column(item)) && pull?.merge === "DIRTY") return ["競合", true];
      if (!["self", "stopped"].includes(column(item)) && pull?.ci?.includes("CI失敗") && pull?.ciState !== "success") return [(pull.ciStale ? "前回確認: " : "") + "CI失敗", true];
      const labels = {self: selfLabel, work: "対応中", stopped: "停止", ci: "CI・マージ待ち", done: "完了"};
      if (column(item) === "work" && item.observation?.review?.status === "waiting") return ["レビュー待ち", false];
      if (column(item) === "ci" && item.observation?.draftPhase === "ci_pending") return ["CI待ち", false];
      return [labels[column(item)], column(item) === "stopped"];
    }
    function repository(pr) {
      try {
        const u = new URL(pr);
        const match = /^\/([^/]+)\/([^/]+)\/pull\/\d+\/?$/.exec(u.pathname);
        return u.protocol === "https:" && u.hostname === "github.com" && match
          ? u.origin + "/" + match[1] + "/" + match[2]
          : null;
      } catch { return null; }
    }
    function link(url, label) {
      const a = node("a", label);
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      return a;
    }
    function linkedText(text) {
      text = text || "";
      const p = node("p", undefined, "msg");
      const pattern = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>"']+)/g;
      let cursor = 0, match;
      while ((match = pattern.exec(text))) {
        let raw = match[2] || match[3], suffix = "";
        if (match[3]) {
          const trimmed = raw.replace(/[.,;:!?）)]+$/, "");
          suffix = raw.slice(trimmed.length);
          raw = trimmed;
        }
        let allowed = false;
        try {
          const url = new URL(raw);
          allowed = url.protocol === "https:" && url.hostname === "github.com" && !url.username && !url.password && !url.port;
        } catch {}
        if (!allowed) continue;
        p.append(document.createTextNode(text.slice(cursor, match.index)), link(raw, match[1] || raw), document.createTextNode(suffix));
        cursor = pattern.lastIndex;
      }
      p.append(document.createTextNode(text.slice(cursor)));
      return p;
    }
    function formattedReport(text, completed = false) {
      const content = node("div");
      for (const line of text.split(/\r?\n/)) {
        if (!line.trim()) continue;
        const plain = line.replace(/^\s*[-*]\s+/, "").trim();
        if (completed && /^(?:(?:作業|実装|対応)(?:が|は)?)?完了しました[。.]?$|^(?:作業ツリー|worktree)(?:の)?(?:後片付け|クリーンアップ)(?:を)?(?:しました|完了しました)[。.]?$/i.test(plain)) continue;
        const cleaned = line.replace(/^\s*#{1,6}\s+/, "").replace(/^\s*[-*]\s+/, "• ").replace(/\*\*([^*]+)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1").replace(/(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>"']+)|\b[0-9a-f]{40}\b/gi, (value, url) => url ? value : value.slice(0, 12));
        const paragraph = linkedText(cleaned);
        if (/^(?:•\s*)?(?:残る制約|制約|未実施|未確認|失敗|留保)[:：]/.test(cleaned)) paragraph.className += " warn";
        content.append(paragraph);
      }
      return content;
    }
    const columns = [["self", "対応待ち"], ["work", "対応中"], ["stopped", "停止"], ["ci", "CI・マージ待ち"], ["done", "完了"]];
    function column(item) {
      if (waiting(item)) return "self";
      const obs = item.observation || {}, p = obs.pr;
      if (!obs.reviewError && obs.review?.status === "failed") return "stopped";
      if (!obs.workerError && active(item)) return "work";
      if (!item.error && !obs.reviewError && obs.review?.status === "waiting") return "work";
      if (done(item)) return "done";
      if (!item.error && questionRows(item).some(q => q.state === "claimed")) return "work";
      if (!item.error && obs.draftPhase === "ci_pending") return "ci";
      if (obs.completion === "stopped") return "stopped";
      if (["sent", "claimed"].includes(obs.handoff?.state)) return "work";
      if (item.error || obs.reviewError || !questionKnown(item)) return "stopped";
      if (p?.state === "OPEN" && !p.draft && p.ci && !p.ciStale && !/未取得|未確認|未完了|キャンセル|失敗/.test(p.ci) && p.merge !== "DIRTY") return "ci";
      return "stopped";
    }
    function boardItems(key) {
      return state.items.filter((i) => !state.excluded.includes(i.group) && column(i) === key && (!state.hideDone || key !== "done"));
    }
    function head() {
      const all = state.items.filter((i) => !state.excluded.includes(i.group));
      const shortNames = {self: "対応待ち", work: "対応中", stopped: "停止", ci: "CI待ち", done: "完了"};
      const filters = columns.map(([key]) => [key, shortNames[key], boardItems(key).length]).filter(([, , count]) => count);
      if (!filters.some(([key]) => key === activeColumn) && filters.length) activeColumn = filters[0][0];
      $("#filters").replaceChildren(
        ...filters.map(([key, name, count]) => {
          const b = button(
            "",
            () => {
              activeColumn = key;
              render();
            },
            "",
          );
          b.setAttribute("aria-pressed", String(activeColumn === key));
          b.append(node("span", name), node("strong", String(count)));
          return b;
        }),
      );
      $("#stamp").textContent = state.refreshing
        ? "更新中"
        : lastStamp
          ? shortTime(lastStamp)
          : "未確認";
      $("#stamp").title = lastStamp ? new Date(lastStamp).toLocaleString() : "";
      $("#refresh").disabled = state.refreshing;
      $("#pr-graph").hidden = (state.prGraph || []).length < 2;
      if ($("#modal").open && $("#modal").dataset.kind === "pr-graph") renderPrGraph();
      $("#next-unread").hidden = !all.some(unread);
      const errors = all.filter((i) => i.error).length;
      $("#missing").textContent = errors ? "未取得 " + errors + "件" : "";
      $("#missing").onclick = () =>
        dialog(
          "未取得",
          errors
            ? all
                .filter((i) => i.error)
                .map((i) => i.title + "：" + i.error)
                .join("\n")
            : "未取得の項目はありません",
        );
      $("#total").replaceChildren(
        node(
          "b",
          "残り " + all.filter((i) => !done(i)).length + "件",
          "purple",
        ),
        node("small", "　対応待ち " + all.filter((i) => column(i) === "self").length + "件　対象 " + all.length + "件"),
      );
      $("#team").textContent = state.team.some((r) => r.state === "unread")
        ? "統括役から回答"
        : "統括役に相談";
    }
    function shortTime(value) {
      return new Date(value).toLocaleString(undefined, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
    }
    function timeLabel(value) {
      const d = new Date(value), label = node("time", shortTime(value));
      label.title = d.toLocaleString();
      label.dateTime = d.toISOString();
      return label;
    }
    function history(item, container, compose) {
      for (const r of requests(item)) {
        const box = node("div", undefined, "conversation"),
          question = node("div", undefined, "message user");
        question.append(node("b", "自分"), timeLabel(r.created * 1000), linkedText(r.body));
        box.append(question);
        if (r.head) {
          if (
            r.pr &&
            r.base &&
            /^[0-9a-f]{40}$/.test(r.base) &&
            /^[0-9a-f]{40}$/.test(r.head)
          )
            box.append(
              link(
                r.pr.split("/pull/")[0] + "/compare/" + r.base + "..." + r.head,
                "依頼時の差分を見る ↗",
              ),
            );
          const current = item.observation?.pr;
          const repo = repository(r.pr);
          if (repo && repo === repository(current?.url) &&
              r.pr.replace(/\/$/, "") === current.url.replace(/\/$/, "") &&
              /^[0-9a-f]{40}$/.test(r.head) && /^[0-9a-f]{40}$/.test(current.head) &&
              r.head !== current.head)
            box.append(link(repo + "/compare/" + r.head + ".." + current.head,
              "依頼後の変更を見る ↗"));
          if (
            item.observation?.pr &&
            (item.observation.pr.head !== r.head ||
              item.observation.pr.base !== r.base)
          )
            box.append(node("small", "現在の対象版とは異なります", "warn"));
        }
        const workerMatches = r.worker && r.worker === item.observation?.worker?.thread && !item.observation?.workerError;
        const guidance = workerMatches ? "担当チャットを開いて確認してください。" : "朝報のチャットで送達先を確認してください。";
        const names = {
          reserved: "送信結果を確認中",
          unknown: r.turn && r.turn === r.baseline
            ? "同じターンへの送達は回答を特定できません。自動で再送せず、" + guidance
            : r.wire_format === "raw" ? "送達結果を特定できません。同じ本文の別の相談と区別できないため、自動で再送せず、" + guidance
            : "送信状況を確認中です。自動で再送せず、" + guidance,
          not_sent: "送信できませんでした",
          sent: "送信済み · 回答待ち",
          stopped: "応答を確認できません",
          unread: "未読の回答",
          read: "既読",
          closed: "確認終了",
        };
        box.append(node("small", names[r.state] || r.state));
        if (r.answer) {
          const answer = node("div", undefined, "message answer");
          answer.append(node("b", "担当"), linkedText(r.answer));
          box.append(answer);
        }
        if (["unread", "read"].includes(r.state)) {
          const actions = node("div", undefined, "row actions");
          actions.append(
            button("続けて相談", () => compose()),
            button("確認を終える", () => transition(r.id, "closed")),
          );
          if (r.state === "unread")
            actions.append(button("既読にする", () => transition(r.id, "read"), "link"));
          box.append(actions);
        }
        container.append(box);
      }
    }
    async function transition(id, next) {
      await post("mark", { id, state: next });
      await load();
    }
    function editor(item, container) {
      const worker = item.observation?.worker || {},
        currentPR = item.observation?.pr || {},
        displayed = {
          worker: worker.thread || null,
          pr: currentPR.url || null,
          base: currentPR.base || null,
          head: currentPR.head || null,
        },
        thread = node("section", undefined, "thread"),
        bar = node("div", undefined, "bar");
      bar.append(node("b", "担当との相談"));
      thread.append(bar);
      if (worker.thread) {
        const name = button(
          "担当チャットを開く",
          () => {
            const message = "担当を開いて " + item.key;
            copyText(message);
            dialog(
              "担当チャットを開く",
              "朝報のチャットに次を送ってください。\n" + message,
            );
          },
          "link",
        );
        bar.append(name);
      }
      const conversation = node("div", undefined, "conversation-history");
      thread.append(conversation);
      const d = draft(item.key), textarea = node("textarea");
      textarea.setAttribute("aria-label", item.title + "への相談");
      textarea.value = d.body;
      textarea.placeholder = "相談内容を書く";
      const mode = "相談";
      let pendingSubmission = null;
      thread.append(textarea);
      const notice = draftMessages.get(item.key);
      const tools = node("div", undefined, "bar"),
        saved = node("small", notice?.body === d.body && notice?.mode === d.mode ? notice.message : d.body ? "下書きを保存しました" : "");
      draftNotices.set(item.key, (message) => { saved.textContent = message; });
      const send = button(
        "送る",
        async () => {
          if (send.disabled || sending.has(item.key)) return;
          sending.add(item.key);
          send.disabled = true;
          textarea.disabled = true;
          if (!pendingSubmission)
            pendingSubmission = {
              item: item.key,
              id: crypto.randomUUID(),
              body: textarea.value,
              mode,
              displayed,
            };
          try {
            saveDraft(item.key, textarea.value, mode);
            await flushDraft(item.key);
            const result = await post("send", pendingSubmission);
            if (result.reused)
              dialog(
                "相談は保存済み",
                "同じ対象版・内容の相談が既にあります。回答や送達状況を確認してください。",
              );
            await load();
          } catch {
          } finally {
            textarea.disabled = false;
            sending.delete(item.key);
            updateComposer();
            render();
          }
        },
        "primary",
      );
      const warning = node("p", "", "warn");
      const updateComposer = () => {
        const current = state.items.find((i) => i.key === item.key)?.observation?.worker || {};
        const sameWorker = current.thread === worker.thread && current.sendable;
        const busy = state.consultations.some((r) => r.worker === worker.thread && ["reserved", "sent", "unknown"].includes(r.state));
        send.disabled = !sameWorker || busy || sending.has(item.key) || !textarea.value.trim();
        warning.textContent = busy ? "同じ担当への依頼が回答待ちです。下書きは保存できます。" : !sameWorker ? current.reason || "担当が未確定です。統括役に相談してください。" : "";
        warning.hidden = !warning.textContent;
      };
      thread.dataset.consultation = item.key;
      thread.refreshHistory = () => {
        conversation.replaceChildren();
        history(state.items.find((i) => i.key === item.key) || item, conversation, () => textarea.focus());
        updateComposer();
      };
      thread.refreshHistory();
      textarea.oninput = () => {
        pendingSubmission = null;
        saveDraft(item.key, textarea.value, mode);
        updateComposer();
      };
      textarea.onkeydown = (event) => {
        if (event.key === "Enter" && event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
          event.preventDefault();
          if (!send.disabled) send.click();
        }
      };
      textarea.onblur = () => {
        flushDraft(item.key).catch(() => {});
      };
      tools.append(saved);
      if (worker.sendable) tools.append(send);
      thread.append(warning);
      if (!worker.sendable)
        tools.append(
          button("相談をコピー", () => copyText(textarea.value), "link"),
        );
      thread.append(tools);
      container.append(thread);
    }
    function questionEditor(item, row, container) {
      const q = row.data, identity = {item: item.key, worker: row.worker, turn: row.turn, questionId: row.id};
      if (q.recipient === "coordinator") return;
      const key = JSON.stringify(identity), box = node("section", undefined, "hint wait");
      box.append(node("h3", q.text));
      if (q.reason) box.append(node("p", q.reason));
      if (row.state === "completed") {
        questionDrafts.delete(key);
        if (row.answer?.body) box.append(node("p", "回答済み: " + row.answer.body));
        container.append(box); return;
      }
      if (row.pending) {
        box.append(node("p", "送達を確認中です。確認できるまで再送できません。"));
        container.append(box); return;
      }
      if (row.answer?.hold && (state.consultations || []).some(r => r.id === row.answer.request && ["sent", "unread", "read", "closed", "stopped"].includes(r.state))) questionDrafts.delete(key);
      if (q.recipient !== "person") {
        box.append(node("p", row.state === "claimed" ? "統括役が対応中" : "統括役の振り分け待ち"));
        container.append(box); return;
      }
      const current = item.observation?.worker || {};
      const needsDelivery = q.kind !== "action" || q.notify;
      const disabled = (needsDelivery && (!current.sendable || item.error)) || item.observation?.workerError || current.thread !== row.worker || !current.turnId;
      const draft = questionDrafts.get(key) || {...row.draft};
      questionDrafts.set(key, draft);
      const persist = () => {
        const saved = {...draft};
        const previous = questionSaves.get(key) || Promise.resolve();
        const next = previous.catch(() => {}).then(() => post("question-draft", {...identity, draft: saved}));
        questionSaves.set(key, next);
        return next;
      };
      if (q.kind === "decision") {
        const choices = node("div", undefined, "question-options");
        let otherRadio;
        for (const option of [...(q.options || []).map(o => ({...o, value: o.text})), {text: "その他（自由入力）", value: "__other__"}, ...((q.options || []).some(o => o.kind === "hold") ? [] : [{text: "保留する", value: "__hold__"}])]) {
          const label = node("label"), input = node("input"), value = option.value || option.text;
          input.type = "radio"; input.name = key; input.value = value; input.checked = draft.choice === value;
          if (value === "__other__") otherRadio = input;
          input.disabled = !!disabled;
          input.onchange = () => { draft.choice = value; persist().catch(() => {}); };
          label.append(input, document.createTextNode(" " + option.text + (option.recommended ? "（推奨）" : "")));
          if (option.reason) label.append(node("small", " " + option.reason));
          choices.append(label);
        }
        box.append(choices);
        const area = node("textarea");
        area.value = draft.other || ""; area.placeholder = "自由入力"; area.disabled = !!disabled;
        area.oninput = () => { draft.other = area.value; draft.choice = "__other__"; otherRadio.checked = true; persist().catch(() => {}); };
        box.append(area);
      }
      const buttonText = q.kind === "action" ? "対応した" : "担当に回答する";
      const submit = button(buttonText, async () => {
        if (submit.disabled || sending.has(key)) return;
        sending.add(key); submit.disabled = true;
        try {
          await persist();
          const p = item.observation?.pr || {};
          await post("question-answer", {...identity, id: crypto.randomUUID(), choice: draft.choice || "", other: draft.other || "", currentTurn: current.turnId, displayed: {worker: current.thread, pr: p.url || null, base: p.base || null, head: p.head || null}});
          await load();
        } catch {} finally { sending.delete(key); submit.disabled = !!disabled; render(); }
      }, "primary");
      submit.disabled = !!disabled;
      box.append(submit);
      if (disabled) box.append(node("p", "担当を確認してから回答してください。", "warn"));
      container.append(box);
    }
    function itemSummary(item) {
      const decisions = openDecisions(item), handoff = item.observation?.handoff;
      return openQuestions(item).find(q => q.data.recipient !== "coordinator")?.data.text || (openQuestions(item).length ? "統括役の振り分け待ち" : "") || decisions[0]?.decision || (!questionRows(item).length && reportQuestion(item) && questionText(item)) || (column(item) === "work" ? (handoff?.state === "claimed" ? "統括役が報告・コミット・検証結果を照合" : handoff?.state === "sent" ? "統括役が報告・コミット・検証結果を照合予定" : item.observation?.review?.stage) : column(item) === "stopped" ? (item.observation?.review?.status === "failed" ? item.observation.review.stage : handoff?.reason || item.observation?.completionReason || "統括役への引き取りが未開始") : column(item) === "ci" ? item.observation?.pr?.ci : "");
    }
    function card(item, detailOnly = false) {
      const article = node("article");
      article.dataset.key = item.key;
      const row = node("div", undefined, "line");
      row.append(node("span", item.group, "card-group"), node("span", unread(item) ? "●" : "", "purple"));
      const p = item.observation?.pr,
        prUrl = p?.url || item.observation?.prUrl,
        issue = item.key.startsWith("gh:")
          ? "https://github.com/" + item.key.slice(3).replace("#", "/issues/")
          : "";
      if (prUrl) row.append(link(prUrl, "PR #" + prUrl.split("/").pop() + " ↗"));
      else if (item.observation?.prRequired) row.append(node("small", "PR未作成"));
      if (p?.state === "OPEN" && p.draft) row.append(node("small", "Draft"));
      const open = () => {
        if (selected && showingDetail) detailPositions.set(selected, $("#detail").scrollTop);
        const position = selected === item.key && showingDetail ? $("#detail").scrollTop : detailPositions.get(item.key) || 0;
        selected = item.key;
        showingDetail = true;
        interacting = false;
        render(true);
        $("#detail").scrollTop = position;
      };
      const title = node("span", item.title, "openrow");
      if (!detailOnly) {
        article.tabIndex = 0;
        article.setAttribute("role", "button");
        article.setAttribute("aria-label", item.title + "の詳細を開く");
        article.onclick = (event) => { if (!event.target.closest("a")) open(); };
        article.onkeydown = (event) => {
          if (event.target === article && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); open(); }
        };
      }
      const [label, error] = priorityStatus(item);
      row.append(title, node("span", label, error ? "stage error" : "stage " + (label === "操作依頼" ? "action" : ["判断待ち", "確認事項"].includes(label) ? "wait" : label === "対応中" ? "work" : "")));
      const kinds = new Set(openQuestions(item).filter(q => q.data.recipient === "person").map(q => q.data.kind));
      if (kinds.has("decision") && kinds.has("action")) row.append(node("span", label === "操作依頼" ? "判断待ち" : "操作依頼", label === "操作依頼" ? "stage wait" : "stage action"));
      if (item.error) row.append(node("small", "更新できない情報あり", "warn"));
      if (["self", "stopped"].includes(column(item)) && p?.merge === "DIRTY") row.append(node("small", "競合", "warn"));
      if (["self", "stopped"].includes(column(item)) && p?.ci?.includes("CI失敗")) row.append(node("small", (p.ciStale ? "前回確認: " : "") + "CI失敗", "warn"));
      if (showingDetail && selected === item.key) article.className = "selected";
      article.append(row);
      const decisions = openDecisions(item);
      const summary = itemSummary(item);
      if (summary) article.append(node("p", summary, "hint excerpt"));

      if (detailOnly) {
        article.replaceChildren();
        article.className = "";
        const heading = node("div", undefined, "detail-head");
        const back = button("← 一覧に戻る", () => { closeDetail(); }, "link");
        back.id = "back";
        heading.append(back);
        if (prUrl) heading.append(link(prUrl, "PR #" + prUrl.split("/").pop() + " ↗"));
        if (p?.state === "OPEN" && p.draft) heading.append(node("small", "Draft"));
        if (issue) heading.append(link(issue, "Issue #" + item.key.split("#").pop() + " ↗"));
        heading.append(node("h2", item.title));
        article.append(heading);
        const body = node("div", undefined, "body");
        for (const q of questionRows(item)) questionEditor(item, q, body);
        if (previousQuestions(item).length) {
          const past = node("details", undefined, "thread");
          past.append(node("summary", "以前の担当に残る確認事項"));
          for (const q of previousQuestions(item)) past.append(node("p", q.data.text));
          body.append(past);
        }
        if (!questionRows(item).length && questionText(item)) {
          const question = node("div", undefined, "hint wait");
          question.append(node("h3", questionText(item)));
          if (item.questionReason && item.question === questionText(item) && item.workerThread === item.observation?.worker?.thread && item.workerTurn === item.observation?.worker?.turnId) question.append(node("p", item.questionReason));
          question.append(node("small", "統括役が確認事項を振り分けます。"));
          body.append(question);
        }
        for (const r of decisions) body.append(node("p", r.decision, "hint wait"));
        if ((questionText(item) || decisions.length) && column(item) !== "stopped") editor(item, body);
        if (column(item) === "stopped") {
          const reason = (item.observation?.review?.status === "failed" && item.observation.review.stage) || item.observation?.handoff?.reason || item.observation?.completionReason;
          if (reason) body.append(node("p", reason, "hint"));
          if (!item.observation?.handoff?.reason) body.append(node("p", "再開に必要な操作が分からない場合は統括役に相談してください。", "hint"));
        }
        else if (item.observation?.completion !== "verified" && item.observation?.completionReason) body.append(node("p", item.observation.completionReason, "hint"));
        if (column(item) !== "done" && status(item)) body.append(node("p", status(item), "hint"));
        if (item.dependencies?.length) body.append(node("p", "依存関係: " + item.dependencies.map((key) => state.items.find((i) => i.key === key)?.title || key).join("、"), "hint"));

        if (item.error)
          body.append(node("p", item.error, "warn"));
        if (p) {
          const versionDetails = node("details", undefined, "thread");
          versionDetails.append(node("summary", "対象版を比較"));
          const line = node("div", undefined, "bar");
          line.append(link(p.url + "/files", "差分を見る ↗"));
          versionDetails.append(line);
          body.append(versionDetails);
        }
        if (item.observation?.worker?.report) {
          const completed = column(item) === "done";
          const report = node(completed ? "section" : "details", undefined, completed ? "" : "thread");
          if (!completed) {
            report.open = !closedReports.has(item.key);
            report.ontoggle = () => {
              if (!report.isConnected) return;
              report.open ? closedReports.delete(item.key) : closedReports.add(item.key);
            };
          }
          const original = item.observation.worker.report.replace(/^朝報結果: [^\r\n]*\r?\n?/gm, "").trim();
          const evidence = item.observation.testEvidence;
          if (!completed) report.append(node("summary", item.observation.workerError && item.observation.workerChecked ? "更新できなかったため、" + shortTime(item.observation.workerChecked) + "の報告を表示中" : "担当の報告"));
          if (evidence && !original.includes(evidence)) report.append(node("p", "検証: " + evidence));
          report.append(formattedReport(original, completed));
          const raw = node("details");
          raw.append(node("summary", "原文"), node("pre", item.observation.worker.report, "msg"));
          report.append(raw);
          body.append(report);
        }
        if (!item.observation?.worker?.report && item.summary) {
          const fallback = node("div", undefined, "thread");
          fallback.append(node("small", item.reportRecordedAt ? "朝報ファイルの更新 " + shortTime(item.reportRecordedAt) : "朝報の記録時刻は不明"), linkedText(item.summary));
          body.append(fallback);
        }
        if ((!questionText(item) && !decisions.length) || column(item) === "stopped") editor(item, body);
        article.append(body);
      }
      return article;
    }
    function render(force = false) {
      head();
      const board = $("#board"), detail = $("#detail"),
        focus = document.activeElement;
      const selectedItem = state.items.find((i) => i.key === selected);
      if (selectedItem && state.excluded.includes(selectedItem.group)) {
        selected = null;
        showingDetail = false;
      }
      if (!force && selected && (interacting || sending.size || (focus?.tagName === "TEXTAREA" && detail.contains(focus)))) {
        if (!interacting && !sending.size && focus?.tagName === "TEXTAREA" && detail.contains(focus)) {
          const top = detail.scrollTop;
          const thread = detail.querySelector("[data-consultation]");
          if (thread?.dataset.consultation === selected) thread.refreshHistory?.();
          detail.scrollTop = top;
        }
        lastState = "";
        return;
      }
      const boardScroll = board.scrollTop, detailScroll = detail.scrollTop;
      for (const section of board.querySelectorAll(".column")) if (section.offsetParent !== null) columnScroll.set(section.dataset.column, section.scrollTop);
      $("#workspace").classList.toggle("show-detail", showingDetail);
      if (!globalThis.morningLive) {
      const fragment = document.createDocumentFragment();
      for (const [key, name] of columns) {
        const items = boardItems(key);
        if (!items.length) continue;
        const section = node("section", undefined, "column" + (activeColumn === key ? " current" : ""));
        section.dataset.column = key;
        section.onscroll = () => document.documentElement.classList.toggle("is-scrolled", section.scrollTop > 20);
        section.append(node("h2", name + " · " + items.length + "件"));
        for (const item of items) section.append(card(item));
        fragment.append(section);
      }
      board.replaceChildren(fragment);
      board.onscroll = () => document.documentElement.classList.toggle("is-scrolled", board.scrollTop > 20);
      board.scrollTop = boardScroll;
      for (const section of board.querySelectorAll(".column")) section.scrollTop = columnScroll.get(section.dataset.column) || 0;
      }
      const chosen = state.items.find((i) => i.key === selected);
      detail.replaceChildren(chosen ? card(chosen, true) : node("p", "一覧から項目を選んでください。", "muted"));
      detail.scrollTop = detailScroll;
    }
    function showDialog(title) {
      const d = $("#modal");
      d.dataset.kind = "";
      d.replaceChildren();
      const bar = node("div", undefined, "bar");
      bar.append(
        node("h2", title),
        button("閉じる", () => d.close(), "link"),
      );
      d.append(bar);
      if (!d.open) d.showModal();
      return d;
    }
    let selectedGraphPr = null;
    function renderPrGraph() {
      const d = showDialog("PRの関係図"), entries = state.prGraph || [];
      d.dataset.kind = "pr-graph";
      const graph = node("div", undefined, "pr-graph"), parents = new Map(), cyclic = new Set();
      const byUrl = new Map(entries.map((e) => [e.url.toLowerCase(), e]));
      const repositories = new Set(entries.flatMap((e) => e.branches ? [e.branches.baseRepository, e.branches.headRepository] : []));
      const commonRepo = repositories.size === 1 ? [...repositories][0] : null;
      const merged = entries.filter((e) => e.snapshot?.state === "MERGED");
      const staleMerged = merged.filter((e) => e.stale).length;
      graph.append(node("p", entries.length + "件中 " + merged.length + "件マージ済み" + (staleMerged ? "（うち" + staleMerged + "件は前回確認）" : ""), "graph-progress"));
      const progress = node("progress");
      progress.max = entries.length;
      progress.value = merged.length;
      progress.setAttribute("aria-label", "マージの進捗");
      graph.append(progress);
      if (commonRepo) graph.append(node("p", commonRepo, "muted"));
      graph.append(node("p", "● Open　◌ Draft　◆ Merged　✕ Closed　？ 未確認", "graph-legend"));
      graph.append(node("p", "━━▶ ブランチの親子関係　┄┄▶ 作業上の依存", "graph-legend"));
      for (const child of entries) {
        if (!child.branches || child.error) continue;
        const matches = entries.filter((parent) => parent !== child && !parent.error && parent.branches &&
          parent.branches.headRepository === child.branches.baseRepository &&
          parent.branches.headName === child.branches.baseName &&
          parent.snapshot?.head === child.snapshot?.base);
        if (matches.length === 1) parents.set(child.url.toLowerCase(), matches[0].url.toLowerCase());
      }
      for (const entry of entries) {
        const visited = new Set(), start = entry.url.toLowerCase();
        let current = start;
        while (current && !visited.has(current)) { visited.add(current); current = parents.get(current); }
        if (current) {
          let member = current;
          do { cyclic.add(member); member = parents.get(member); } while (member !== current);
        }
      }
      for (const url of cyclic) parents.delete(url);
      const depth = (url) => parents.has(url) ? 1 + depth(parents.get(url)) : 0;
      const levels = [];
      for (const entry of entries) {
        const row = depth(entry.url.toLowerCase());
        (levels[row] ||= []).push(entry);
      }
      const width = Math.max(1, ...levels.map((row) => row.length)) * 270 + 100;
      const height = levels.length * 196 + 20;
      const positions = new Map();
      levels.forEach((row, y) => row.forEach((entry, x) => positions.set(entry.url.toLowerCase(), {
        x: (width - row.length * 270) / 2 + x * 270 + 10, y: y * 196 + 10,
      })));
      const viewport = node("div", undefined, "graph-viewport");
      const canvas = node("div", undefined, "graph-canvas");
      canvas.style.width = width + "px";
      canvas.style.height = height + "px";
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "graph-wires");
      svg.setAttribute("width", width);
      svg.setAttribute("height", height);
      svg.setAttribute("aria-hidden", "true");
      function wire(from, to, dependency) {
        const a = positions.get(from), b = positions.get(to);
        if (!a || !b) return;
        const offset = dependency ? 16 : 0;
        const x1 = a.x + 120 + offset, y1 = a.y + 154, x2 = b.x + 120 + offset, y2 = b.y;
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        const arrow = document.createElementNS("http://www.w3.org/2000/svg", "path");
        if (y2 - y1 > 196) {
          const lane = Math.min(...Array.from(positions.values(), (pos) => pos.x)) - 25;
          path.setAttribute("d", `M ${x1} ${y1} L ${x1} ${y1 + 20} L ${lane} ${y1 + 20} L ${lane} ${y2 - 20} L ${x2} ${y2 - 20} L ${x2} ${y2 - 5}`);
          arrow.setAttribute("d", `M ${x2 - 4} ${y2 - 10} L ${x2} ${y2 - 4} L ${x2 + 4} ${y2 - 10}`);
        } else if (b.y < a.y) {
          const lane = Math.min(...Array.from(positions.values(), (pos) => pos.x)) - 25;
          path.setAttribute("d", `M ${x1} ${a.y} L ${x1} ${a.y - 20} L ${lane} ${a.y - 20} L ${lane} ${b.y + 174} L ${x2} ${b.y + 174} L ${x2} ${b.y + 159}`);
          arrow.setAttribute("d", `M ${x2 - 4} ${b.y + 164} L ${x2} ${b.y + 158} L ${x2 + 4} ${b.y + 164}`);
        } else if (y2 > y1) {
          const middle = (y1 + y2) / 2;
          path.setAttribute("d", `M ${x1} ${y1} C ${x1} ${middle}, ${x2} ${middle}, ${x2} ${y2 - 5}`);
          arrow.setAttribute("d", `M ${x2 - 4} ${y2 - 10} L ${x2} ${y2 - 4} L ${x2 + 4} ${y2 - 10}`);
        } else if (a.y === b.y && Math.abs(a.x - b.x) === 270) {
          const rightward = a.x < b.x, startX = rightward ? a.x + 240 : a.x, endX = rightward ? b.x : b.x + 240;
          const midY = a.y + 77, direction = rightward ? 1 : -1;
          path.setAttribute("d", `M ${startX} ${midY} L ${endX - direction * 5} ${midY}`);
          arrow.setAttribute("d", `M ${endX - direction * 10} ${midY - 4} L ${endX - direction * 4} ${midY} L ${endX - direction * 10} ${midY + 4}`);
        } else {
          const lane = Math.max(a.y, b.y) + 174;
          const startX = a.x + 120 + offset, endX = b.x + 120 + offset;
          path.setAttribute("d", `M ${startX} ${a.y + 154} C ${startX} ${lane}, ${endX} ${lane}, ${endX} ${b.y + 159}`);
          arrow.setAttribute("d", `M ${endX - 4} ${b.y + 164} L ${endX} ${b.y + 158} L ${endX + 4} ${b.y + 164}`);
        }
        path.setAttribute("class", dependency ? "graph-wire dependency" : "graph-wire");
        arrow.setAttribute("class", dependency ? "graph-wire dependency" : "graph-wire");
        svg.append(path, arrow);
      }
      for (const [child, parent] of parents) wire(parent, child, false);
      for (const entry of entries) for (const dep of entry.dependsOn || []) wire(dep.toLowerCase(), entry.url.toLowerCase(), true);
      canvas.append(svg);
      const reviews = {APPROVED: "承認済み", CHANGES_REQUESTED: "変更依頼", REVIEW_REQUIRED: "レビュー待ち"};
      function blockers(entry) {
        const p = entry.snapshot || {}, parent = byUrl.get(parents.get(entry.url.toLowerCase())), result = [];
        if (cyclic.has(entry.url.toLowerCase())) result.push("ブランチ関係が循環しています");
        if (entry.error) result.push(entry.error);
        if (p.state === "OPEN" && parent) result.push(parent.snapshot?.state === "MERGED" ? "マージ後の取り込み先を確認" : "PR #" + parent.url.split("/").pop() + "待ち");
        if (p.state === "OPEN" && p.merge === "DIRTY") result.push("競合の解消待ち");
        if (p.state === "OPEN" && p.ci?.includes("失敗")) result.push(p.ciStale ? "CIの再確認待ち" : "CIの修正待ち");
        if (p.state === "OPEN" && p.reviewDecision === "REVIEW_REQUIRED") result.push("レビュー待ち");
        if (p.state === "OPEN" && p.merge === "BLOCKED") result.push("GitHubのマージ条件を確認");
        if (p.state === "OPEN" && p.merge === "BEHIND") result.push("取り込み先の更新待ち");
        if (p.state === "OPEN" && !["CLEAN", "DIRTY", "BLOCKED", "BEHIND"].includes(p.merge)) result.push("マージ可否を確認");
        return result;
      }
      function status(entry) {
        const p = entry.snapshot || {};
        if (p.state === "MERGED") return ["merged", "◆ Merged"];
        if (p.state === "CLOSED") return ["closed", "✕ Closed"];
        if (p.state === "OPEN") return p.draft ? ["draft", "◌ Draft"] : ["open", "● Open"];
        return ["unknown", "？ 未確認"];
      }
      const detail = node("aside", undefined, "graph-detail");
      function select(entry) {
        selectedGraphPr = entry.url.toLowerCase();
        const p = entry.snapshot || {}, parent = byUrl.get(parents.get(selectedGraphPr));
        const bar = node("div", undefined, "bar");
        bar.append(node("b", "PR #" + entry.url.split("/").pop() + " · " + status(entry)[1]), button("閉じる", () => { selectedGraphPr = null; detail.hidden = true; }, "link"));
        detail.replaceChildren(bar, node("h2", (entry.title || entry.branches?.title || "タイトル取得不可") + (entry.titleStale ? "（前回確認）" : "")));
        if (entry.stale) detail.append(node("p", "前回確認の情報", "warn"));
        detail.append(node("p", "ブランチ: " + (entry.branches ? entry.branches.baseName + " ← " + entry.branches.headName : "未確認")));
        detail.append(node("p", "CI: " + (p.ci ? (p.ciStale ? "前回確認: " : "") + p.ci : "未確認")));
        detail.append(node("p", "レビュー: " + (reviews[p.reviewDecision] || "未確認")));
        const reasons = blockers(entry);
        if (reasons.length) detail.append(node("p", "阻害要因: " + reasons.join("・"), "warn"));
        if (parent) detail.append(node("p", "親: PR #" + parent.url.split("/").pop()));
        const children = entries.filter((e) => parents.get(e.url.toLowerCase()) === selectedGraphPr || (e.dependsOn || []).some((url) => url.toLowerCase() === selectedGraphPr));
        if (children.length) detail.append(node("h3", "後続のPR"));
        for (const child of children) {
          const kinds = [];
          if (parents.get(child.url.toLowerCase()) === selectedGraphPr) kinds.push("子ブランチ");
          if ((child.dependsOn || []).some((url) => url.toLowerCase() === selectedGraphPr)) kinds.push("作業依存");
          detail.append(button("#" + child.url.split("/").pop() + " " + (child.title || child.branches?.title || "タイトル取得不可") + "（" + kinds.join("・") + "）", () => select(child), "graph-child"));
        }
        if (entry.dependsOn?.length) detail.append(node("p", "作業上の依存: " + entry.dependsOn.map((url) => "PR #" + url.split("/").pop()).join("、")));
        if (entry.stage) detail.append(node("p", entry.stage.head === p.head ? "統括役の確認: " + entry.stage.label : "統括役の工程: 対象版が変わったため未確認"));
        const matchingItems = state.items.filter((item) => !state.excluded.includes(item.group) && (item.observation?.pr?.url || item.observation?.prUrl || "").toLowerCase() === selectedGraphPr);
        for (const item of matchingItems) detail.append(button("案件詳細: " + item.title, () => {
          d.close();
          selected = item.key;
          showingDetail = true;
          interacting = false;
          render(true);
          $("#detail").scrollTop = detailPositions.get(item.key) || 0;
        }, "graph-child"));
        detail.append(link(entry.url, "GitHubで開く ↗"));
        detail.hidden = false;
      }
      for (const entry of entries) {
        const p = entry.snapshot || {}, pos = positions.get(entry.url.toLowerCase()), [kind, label] = status(entry);
        const card = node("div", undefined, "graph-card graph-" + kind);
        card.style.left = pos.x + "px";
        card.style.top = pos.y + "px";
        const top = node("div", undefined, "bar");
        const statusIcon = node("span", label.split(" ")[0], "graph-status");
        statusIcon.setAttribute("aria-label", label.slice(2));
        top.append(statusIcon, link(entry.url, "#" + entry.url.split("/").pop() + " ↗"));
        const choose = button((entry.title || entry.branches?.title || "タイトル取得不可") + (entry.titleStale ? "（前回確認）" : ""), () => select(entry), "graph-select");
        const indicators = [];
        if (p.ci) {
          const symbol = p.ci.includes("失敗") ? "✕" : /未取得|未確認|キャンセル|未完了/.test(p.ci) ? "？" : /実行中|実行待ち/.test(p.ci) ? "◷" : "✓";
          indicators.push(symbol + " " + p.ci + (p.ciStale ? "（前回）" : ""));
        }
        if (p.reviewDecision === "APPROVED") indicators.push("✓ レビュー");
        if (p.reviewDecision === "CHANGES_REQUESTED") indicators.push("✕ 変更依頼");
        if (p.reviewDecision === "REVIEW_REQUIRED") indicators.push("◷ レビュー待ち");
        if (p.merge === "DIRTY") indicators.push("競合");
        if (entry.error || cyclic.has(entry.url.toLowerCase())) indicators.push("確認が必要");
        card.append(top, choose, node("small", entry.branches ? (commonRepo ? "" : entry.branches.headRepository + ":") + entry.branches.headName : "ブランチ未確認"), node("small", indicators.join(" · "), p.merge === "DIRTY" || p.ci?.includes("失敗") || entry.error ? "warn" : ""));
        canvas.append(card);
      }
      viewport.append(canvas);
      graph.append(viewport, detail);
      d.append(graph);
      const chosen = byUrl.get(selectedGraphPr);
      if (chosen) select(chosen); else detail.hidden = true;
    }
    $("#pr-graph").onclick = renderPrGraph;
    $("#modal").onclick = (event) => {
      const d = $("#modal");
      if (d.dataset.kind !== "pr-graph" || event.target !== d) return;
      const rect = d.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) d.close();
    };
    $("#modal").onkeydown = (event) => {
      if (event.key !== "Escape" || $("#modal").dataset.kind !== "pr-graph") return;
      event.preventDefault();
      event.stopPropagation();
      $("#modal").close();
    };
    function dialog(title, text) {
      const d = showDialog(title);
      d.append(node("p", text, "msg"));
    }
    async function copyText(value) {
      if (!value.trim()) return;
      try {
        await navigator.clipboard.writeText(value);
        $("#notice").textContent = "コピーしました";
      } catch {
        dialog("コピー", value);
      }
    }
    function scope() {
      const d = showDialog("フィルター"),
        groups = [...new Set(state.items.map((i) => i.group))],
        choices = [],
        hideLabel = node("label", undefined, "check"),
        hide = node("input");
      hide.type = "checkbox";
      hide.checked = !!state.hideDone;
      hideLabel.append(hide, document.createTextNode("完了を隠す"));
      d.append(hideLabel);
      for (const group of groups) {
        const label = node("label", undefined, "check"),
          box = node("input");
        box.type = "checkbox";
        box.checked = !state.excluded.includes(group);
        label.append(box, document.createTextNode(group));
        d.append(label);
        choices.push([group, box]);
      }
      d.append(
        button(
          "一覧に反映",
          async () => {
            await post("exclude", {
              groups: choices.filter(([, b]) => !b.checked).map(([g]) => g),
              hideDone: hide.checked,
            });
            d.close();
            await load();
          },
          "primary",
        ),
      );
    }
    function team() {
      const d = showDialog("統括役に相談"),
        visibleKeys = new Set(
          state.items
            .filter((i) => !state.excluded.includes(i.group))
            .map((i) => i.key),
        ),
        selected = new Set(
          (state.teamSelected || []).filter((key) => visibleKeys.has(key)),
        );
      let pendingSubmission = null;
      d.append(node("p", "一緒に確認したい対象を選んでください。", "muted"));
      const list = node("div", undefined, "team-list");
      for (const item of state.items.filter(
        (i) => !state.excluded.includes(i.group),
      )) {
        const label = node("label", undefined, "check"),
          box = node("input");
        box.type = "checkbox";
        box.checked = selected.has(item.key);
        box.onchange = () => {
          box.checked ? selected.add(item.key) : selected.delete(item.key);
          pendingSubmission = null;
          post("team-selection", { items: [...selected] }).catch(() => {});
        };
        label.append(box, document.createTextNode(item.title));
        list.append(label);
      }
      d.append(list);
      const input = node("textarea");
      input.placeholder = "統括役への相談";
      input.value = draft("__team__").body;
      input.oninput = () => {
        pendingSubmission = null;
        saveDraft("__team__", input.value, "質問");
      };
      d.append(input);
      const submit = button(
        "相談を保存",
        async () => {
          if (submit.disabled) return;
          submit.disabled = true;
          input.disabled = true;
          for (const box of list.querySelectorAll("input")) box.disabled = true;
          if (!pendingSubmission)
            pendingSubmission = {
              id: crypto.randomUUID(),
              items: [...selected],
              body: input.value,
            };
          try {
            await flushDraft("__team__");
            const r = await post("team", pendingSubmission);
            d.close();
            dialog(
              "相談を保存しました",
              (r.reused
                ? "同じ相談は保存済みです。対象版は最初に保存した時点のものです。\n"
                : "") +
                (r.waiting === 1
                  ? "朝報のチャットで「相談した」と伝えてください。"
                  : "朝報のチャットで「相談した " +
                    r.id +
                    "」と伝えてください。"),
            );
            await load();
          } catch {
          } finally {
            submit.disabled = false;
            input.disabled = false;
            for (const box of list.querySelectorAll("input"))
              box.disabled = false;
          }
        },
        "primary",
      );
      d.append(submit);
      for (const row of state.team) {
        d.append(
          node(
            "small",
            "依頼 " +
              row.id +
              " · " +
              ({
                waiting: "合図待ち",
                unread: "未読",
                read: "既読",
                closed: "確認終了",
              }[row.state] || row.state),
          ),
        );
        try {
          d.append(
            node(
              "small",
              "対象: " +
                JSON.parse(row.targets)
                  .map((item) => item.title)
                  .join("、"),
            ),
          );
        } catch {}
        d.append(node("p", row.body, "msg"));
        if (row.answer) d.append(node("p", row.answer, "msg"));
        if (row.state === "unread")
          d.append(
            button("既読にする", async () => {
              await post("team-mark", { id: row.id, state: "read" });
              await load();
              team();
            }),
          );
        if (row.state === "read")
          d.append(
            button("確認を終える", async () => {
              await post("team-mark", { id: row.id, state: "closed" });
              await load();
              team();
            }),
          );
      }
    }
    async function load() {
      const sequence = ++loadVersion,
        startedAt = saveVersion;
      try {
        const next = await api("state");
        if (sequence < appliedLoad) return;
        appliedLoad = sequence;
        for (const [item, saved] of savedDrafts) {
          if (saved.version > startedAt) next.drafts[item] = saved.value;
          else savedDrafts.delete(item);
        }
        const serialized = JSON.stringify(next);
        if (serialized === lastState) return;
        lastState = serialized;
        state = next;
        const checks = state.items
          .map((i) => i.checked)
          .filter(Boolean)
          .sort();
        lastStamp = checks.at(-1) || "";
        render();
      } catch (e) {
        notify(e);
      }
    }
    function closeDetail() {
      if (selected) detailPositions.set(selected, $("#detail").scrollTop);
      showingDetail = false;
      interacting = false;
      render(true);
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && showingDetail && !$("#modal").open) closeDetail();
    });
    document.addEventListener("click", (event) => {
      if (event.composedPath?.().includes($("#live-root"))) return;
      if (showingDetail && !$("#modal").open && !event.target.closest("#detail, #modal, article, button, a")) closeDetail();
    });
    document.addEventListener("pointerdown", () => { interacting = true; }, true);
    document.addEventListener("click", () => { interacting = false; }, true);
    document.addEventListener("pointerup", () => { setTimeout(() => { interacting = false; }, 0); });
    document.addEventListener("pointercancel", () => { interacting = false; });
    $("#next-unread").onclick = () => {
      const items = state.items.filter((i) => !state.excluded.includes(i.group) && unread(i));
      if (!items.length) return;
      const index = items.findIndex((i) => i.key === selected);
      if (selected && showingDetail) detailPositions.set(selected, $("#detail").scrollTop);
      selected = items[(index + 1) % items.length].key;
      const position = detailPositions.get(selected) || 0;
      activeColumn = column(items[(index + 1) % items.length]);
      showingDetail = true;
      render();
      $("#detail").scrollTop = position;
    };
    $("#scope").onclick = scope;
    $("#team").onclick = team;
    $("#refresh").onclick = async () => {
      try {
        await post("refresh", {});
        await load();
      } catch {}
    };
    $("#theme").onclick = () => {
      theme =
        (theme ||
          (matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "light")) === "light"
          ? "dark"
          : "light";
      document.documentElement.style.colorScheme = theme;
    };
    load();
    setInterval(load, 2000);

