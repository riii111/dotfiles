(() => {
  const originalRender = render;
  const changed = () => document.dispatchEvent(new Event("morning-state"));
  render = (...args) => {
    originalRender(...args);
    changed();
  };
  const originalNotify = notify;
  notify = (...args) => {
    originalNotify(...args);
    changed();
  };
  const originalCopy = copyText;
  copyText = async (...args) => {
    await originalCopy(...args);
    changed();
  };
  const originalClose = closeDetail;
  const originalSaveDraft = saveDraft;
  saveDraft = (...args) => {
    originalSaveDraft(...args);
    changed();
  };
  closeDetail = () => {
    const key = selected;
    originalClose();
    requestAnimationFrame(() => {
      const cards = $("#live-root").shadowRoot?.querySelectorAll("[data-item-key]") || [];
      Array.from(cards).find((card) => card.dataset.itemKey === key)?.focus();
    });
  };
  globalThis.morningLive = {
    snapshot: () => ({
      state,
      selected,
      showingDetail,
      columns,
      stamp: lastStamp,
      failure: $("#failure").textContent,
      notice: $("#notice").textContent,
      items: state.items.map((item) => ({
        item,
        column: column(item),
        priority: priorityStatus(item),
        unread: unread(item),
        summary: itemSummary(item),
        status: status(item),
        hasDraft: !!draft(item.key).body?.trim() || questionRows(item).some((row) => {
          if (row.state === "completed") return false;
          const key = JSON.stringify({item: item.key, worker: row.worker, turn: row.turn, questionId: row.id});
          const value = questionDrafts.get(key) || row.draft || {};
          return !!(value.choice || value.other?.trim());
        }),
        kinds: openQuestions(item).filter((q) => q.data.recipient === "person").map((q) => q.data.kind),
      })),
    }),
    open: (key) => {
      const item = state.items.find((entry) => entry.key === key);
      if (!item || state.excluded.includes(item.group)) return;
      if (selected && showingDetail) detailPositions.set(selected, $("#detail").scrollTop);
      selected = key;
      showingDetail = true;
      interacting = false;
      render(true);
      $("#detail").scrollTop = detailPositions.get(key) || 0;
    },
    close: closeDetail,
    scope,
    team,
    nextUnread: () => $("#next-unread").click(),
    missing: () => $("#missing").click(),
    refresh: () => $("#refresh").click(),
    theme: () => $("#theme").click(),
  };
})();
