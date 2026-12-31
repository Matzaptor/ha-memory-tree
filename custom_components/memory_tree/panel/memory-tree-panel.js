/*
 * Review panel of Memory Tree.
 *
 * Memory text can come from anybody who talks to a satellite: it only ever reaches the
 * page through textContent and form values, never as HTML.
 */

const MAX_DEPTH = 4;

const STRINGS = {
  en: {
    title: "Memory",
    me: "My memories",
    home: "Home",
    commons: "Common knowledge",
    loading: "Loading…",
    pick: "Choose a topic on the left.",
    notIdentified:
      "Your account is shared or has no person, so you only see what an unidentified speaker may see.",
    newTopic: "New topic",
    newSubtopic: "New subtopic",
    newSpace: "New shared space",
    edit: "Edit",
    remove: "Delete",
    confirmRemove: "Confirm delete",
    confirmRemoveAll: "Delete it and {count} memories",
    save: "Save",
    cancel: "Cancel",
    confirm: "Confirm",
    name: "Name",
    description: "Description",
    notes: "Notes",
    memories: "Memories",
    noMemories: "No memories here.",
    addMemory: "Add a memory",
    text: "Text",
    pinned: "Always in mind",
    expires: "Last day it is true",
    topic: "Topic",
    unverified: "Unverified",
    expired: "Expired",
    by: "by {name}",
    export: "Export",
    detached: "Removed persons",
    detachedCount: "{count} memories, hidden from everybody",
    attach: "Give to…",
    emptySpace: "No topics yet.",
    audience: "Who else can hear it",
    audienceDefaultPerson: "Only me",
    audienceDefaultShared: "As set in the options",
    audienceHousehold: "Everyone who lives here",
    audienceEveryone: "Anyone, also an unrecognised voice",
    sharedHousehold: "Shared with the household",
    sharedEveryone: "Anyone can hear it",
    readOnly: "Shared with you: read only.",
    errors: {
      sensitive: "This looks like a password, a code or bank data: it is not stored.",
      duplicate: "This is already saved.",
      forbidden: "You are not allowed to do this.",
      limit: "A limit has been reached.",
      rate_limit: "Too many changes in the last hour. Try again later.",
      not_found: "It no longer exists.",
      not_loaded: "Memory Tree is not loaded.",
    },
  },
  it: {
    title: "Memoria",
    me: "Le mie memorie",
    home: "Casa",
    commons: "Conoscenze comuni",
    loading: "Caricamento…",
    pick: "Scegli un argomento a sinistra.",
    notIdentified:
      "Il tuo account è condiviso o non ha una persona: vedi solo ciò che vede chi non è identificato.",
    newTopic: "Nuovo argomento",
    newSubtopic: "Nuovo sotto-argomento",
    newSpace: "Nuovo spazio condiviso",
    edit: "Modifica",
    remove: "Elimina",
    confirmRemove: "Conferma eliminazione",
    confirmRemoveAll: "Elimina anche {count} memorie",
    save: "Salva",
    cancel: "Annulla",
    confirm: "Conferma",
    name: "Nome",
    description: "Descrizione",
    notes: "Note",
    memories: "Memorie",
    noMemories: "Qui non c'è nessuna memoria.",
    addMemory: "Aggiungi una memoria",
    text: "Testo",
    pinned: "Sempre presente",
    expires: "Ultimo giorno di validità",
    topic: "Argomento",
    unverified: "Non verificata",
    expired: "Scaduta",
    by: "di {name}",
    export: "Esporta",
    detached: "Persone rimosse",
    detachedCount: "{count} memorie, nascoste a tutti",
    attach: "Assegna a…",
    emptySpace: "Ancora nessun argomento.",
    audience: "Chi altro può sentirla",
    audienceDefaultPerson: "Solo io",
    audienceDefaultShared: "Come da opzioni",
    audienceHousehold: "Chi abita in casa",
    audienceEveryone: "Chiunque, anche una voce non riconosciuta",
    sharedHousehold: "Condivisa con chi abita in casa",
    sharedEveryone: "La può sentire chiunque",
    readOnly: "Condivise con te: solo lettura.",
    errors: {
      sensitive: "Sembra una password, un codice o un dato bancario: non viene salvato.",
      duplicate: "È già salvata.",
      forbidden: "Non hai il permesso.",
      limit: "È stato raggiunto un limite.",
      rate_limit: "Troppe modifiche nell'ultima ora. Riprova più tardi.",
      not_found: "Non esiste più.",
      not_loaded: "Memory Tree non è caricata.",
    },
  },
};

const STYLE = `
  :host { display: block; height: 100%; overflow: auto; color: var(--primary-text-color);
    background: var(--primary-background-color); font-family: var(--ha-font-family-body, sans-serif); }
  header { display: flex; align-items: center; gap: 12px; height: var(--header-height, 56px);
    padding: 0 16px; background: var(--app-header-background-color);
    color: var(--app-header-text-color); position: sticky; top: 0; z-index: 1; }
  header h1 { font-size: 20px; font-weight: 400; margin: 0; flex: 1; }
  main { display: grid; grid-template-columns: minmax(220px, 320px) 1fr; gap: 16px; padding: 16px;
    align-items: start; }
  :host([narrow]) main { grid-template-columns: 1fr; }
  .card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color); padding: 12px 16px; }
  nav button.node { display: flex; justify-content: space-between; gap: 8px; width: 100%;
    text-align: left; border: 0; background: none; padding: 8px; border-radius: 8px; }
  nav button.node[aria-current="true"] { background: var(--secondary-background-color);
    color: var(--primary-color); }
  nav button.owner { font-weight: 600; }
  button, input, textarea, select { font: inherit; color: inherit; }
  button { cursor: pointer; border: 1px solid var(--divider-color); border-radius: 8px;
    background: var(--card-background-color); padding: 6px 12px; }
  button.primary { background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, #fff); }
  button.danger { color: var(--error-color); }
  header button { background: none; border-color: transparent; color: inherit; }
  input:not([type=checkbox]), textarea, select { box-sizing: border-box; width: 100%; padding: 8px;
    border: 1px solid var(--divider-color); border-radius: 8px;
    background: var(--card-background-color); }
  label { display: block; margin: 8px 0; }
  label.check { display: flex; gap: 8px; align-items: center; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 8px 0; }
  .memory { border-top: 1px solid var(--divider-color); padding: 8px 0; }
  .memory p { margin: 0 0 4px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .meta { color: var(--secondary-text-color); font-size: 13px; }
  .badge { border: 1px solid var(--warning-color, #c77700); color: var(--warning-color, #c77700);
    border-radius: 6px; padding: 0 6px; font-size: 12px; }
  .error { border-color: var(--error-color); color: var(--error-color); margin: 0 16px; }
  .notice { margin: 16px 16px 0; }
  h2 { margin: 4px 0 8px; font-size: 18px; } h3 { font-size: 16px; margin: 16px 0 4px; }
`;

function element(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "text") node.textContent = value;
    else if (key === "onclick" || key === "oninput" || key === "onchange")
      node.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "checked") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter(Boolean));
  return node;
}

class MemoryTreePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._selected = null;
    this._form = null;
    this._armed = null;
    this._error = "";
    this._loads = 0;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first && this.isConnected) this._start();
  }

  set narrow(narrow) {
    this.toggleAttribute("narrow", narrow);
  }

  connectedCallback() {
    if (this._hass) this._start();
  }

  disconnectedCallback() {
    this._unsubscribe?.then((unsubscribe) => unsubscribe()).catch(() => {});
    this._unsubscribe = undefined;
  }

  _start() {
    if (this._unsubscribe) return;
    this._unsubscribe = this._hass.connection.subscribeMessage(() => this._load(), {
      type: "memory_tree/subscribe",
    });
    this._unsubscribe.catch((error) => this._fail(error));
    this._load();
  }

  _t(key, values = {}) {
    const language = (this._hass?.language || "en").split("-")[0];
    let text = (STRINGS[language] || STRINGS.en)[key];
    for (const [name, value] of Object.entries(values)) text = text.replace(`{${name}}`, value);
    return text;
  }

  _fail(error) {
    this._error = this._t("errors")[error.code] || error.message || String(error.code);
    this._render();
  }

  async _call(command, data = {}) {
    return this._hass.callWS({ type: `memory_tree/${command}`, ...data });
  }

  async _load() {
    const load = ++this._loads;
    try {
      const data = await this._call("get");
      // Only the newest answer counts
      if (load !== this._loads) return;
      this._data = data;
      this._render();
    } catch (error) {
      this._fail(error);
    }
  }

  async _act(command, data) {
    try {
      await this._call(command, data);
      this._error = "";
      this._form = null;
      this._armed = null;
      await this._load();
    } catch (error) {
      this._fail(error);
    }
  }

  _select(ownerId, branchId = null) {
    this._selected = { ownerId, branchId };
    this._form = null;
    this._armed = null;
    this._error = "";
    this._render();
  }

  _open(form) {
    this._form = form;
    this._armed = null;
    this._error = "";
    this._render();
  }

  _ownerName(owner) {
    if (["me", "home", "commons"].includes(owner.key)) return this._t(owner.key);
    return owner.name;
  }

  _render() {
    const focus = this.shadowRoot.activeElement?.dataset?.field;
    const root = [
      element("style", { text: STYLE }),
      element(
        "header",
        {},
        this.hasAttribute("narrow") &&
          element("button", {
            text: "☰",
            "aria-label": "Menu",
            onclick: () =>
              this.dispatchEvent(
                new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })
              ),
          }),
        element("h1", { text: this._t("title") }),
        this._data && element("button", { text: this._t("export"), onclick: () => this._export() })
      ),
    ];
    if (this._error) root.push(element("div", { class: "card error", role: "alert", text: this._error }));
    if (!this._data) {
      root.push(element("main", { text: this._t("loading") }));
    } else {
      if (!this._data.identified)
        root.push(element("div", { class: "card notice", text: this._t("notIdentified") }));
      root.push(element("main", {}, this._nav(), this._detail()));
    }
    this.shadowRoot.replaceChildren(...root);
    if (focus) this.shadowRoot.querySelector(`[data-field="${focus}"]`)?.focus();
  }

  _node(label, depth, current, onclick, extra, isOwner) {
    return element(
      "button",
      {
        class: isOwner ? "node owner" : "node",
        style: `padding-left:${8 + depth * 16}px`,
        "aria-current": current ? "true" : "false",
        onclick,
      },
      element("span", { text: label }),
      extra
    );
  }

  _nav() {
    const nodes = [];
    for (const owner of this._data.owners) {
      const isCurrent = (branchId) =>
        this._selected?.ownerId === owner.id && this._selected.branchId === branchId;
      nodes.push(
        this._node(this._ownerName(owner), 0, isCurrent(null), () => this._select(owner.id), null, true)
      );
      const walk = (parentId, depth) => {
        for (const branch of owner.branches.filter((b) => b.parent_id === parentId)) {
          const count = owner.memories.filter((m) => m.branch_id === branch.id).length;
          nodes.push(
            this._node(
              branch.name,
              depth,
              isCurrent(branch.id),
              () => this._select(owner.id, branch.id),
              element("span", {
                class: branch.unverified ? "badge" : "meta",
                text: branch.unverified ? "?" : String(count),
              })
            )
          );
          walk(branch.id, depth + 1);
        }
      };
      walk(null, 1);
    }
    const extra = [];
    if (this._data.identified) {
      extra.push(
        this._form?.kind === "space"
          ? this._spaceForm()
          : element(
              "div",
              { class: "row" },
              element("button", {
                text: this._t("newSpace"),
                onclick: () => this._open({ kind: "space", name: "", description: "" }),
              })
            )
      );
    }
    if (this._data.detached?.length) extra.push(this._detached());
    return element("nav", { class: "card" }, nodes, extra);
  }

  _detached() {
    return element(
      "div",
      {},
      element("h3", { text: this._t("detached") }),
      this._data.detached.map((owner) =>
        element(
          "div",
          { class: "memory" },
          element("p", { text: owner.name }),
          element("div", { class: "meta", text: this._t("detachedCount", { count: owner.memories }) }),
          element(
            "div",
            { class: "row" },
            this._deleteButton(`detached-${owner.id}`, () =>
              this._act("detached/delete", { owner_id: owner.id })
            ),
            element(
              "select",
              {
                "aria-label": this._t("attach"),
                onchange: (event) =>
                  event.target.value &&
                  this._act("detached/attach", { owner_id: owner.id, person_id: event.target.value }),
              },
              element("option", { value: "", text: this._t("attach") }),
              this._data.persons.map((p) => element("option", { value: p.id, text: p.name }))
            )
          )
        )
      )
    );
  }

  _deleteButton(key, action, label) {
    const armed = this._armed === key;
    return element("button", {
      class: "danger",
      text: armed ? label || this._t("confirmRemove") : this._t("remove"),
      onclick: () => {
        if (armed) return action();
        this._armed = key;
        this._render();
        return undefined;
      },
    });
  }

  _field(name, label, tag = "input", props = {}) {
    const isCheck = props.type === "checkbox";
    const input = element(tag, {
      ...props,
      "data-field": name,
      [isCheck ? "checked" : "value"]: this._form[name],
      oninput: (event) => {
        this._form[name] = isCheck ? event.target.checked : event.target.value;
      },
    });
    const caption = element("span", { text: label });
    return isCheck
      ? element("label", { class: "check" }, input, caption)
      : element("label", {}, caption, input);
  }

  _formButtons(onSave) {
    return element(
      "div",
      { class: "row" },
      element("button", { class: "primary", text: this._t("save"), onclick: onSave }),
      element("button", { text: this._t("cancel"), onclick: () => this._open(null) })
    );
  }

  _spaceForm() {
    return element(
      "div",
      {},
      element("h3", { text: this._t("newSpace") }),
      this._field("name", this._t("name")),
      this._field("description", this._t("description")),
      this._formButtons(() =>
        this._act("owner/add", { name: this._form.name, description: this._form.description })
      )
    );
  }

  _branchForm(title) {
    const form = this._form;
    return element(
      "div",
      {},
      element("h3", { text: title }),
      this._field("name", this._t("name")),
      this._field("description", this._t("description")),
      this._field("notes", this._t("notes"), "textarea", { rows: 3 }),
      this._formButtons(() => {
        const data = { name: form.name, description: form.description, notes: form.notes };
        if (form.branchId) data.branch_id = form.branchId;
        else Object.assign(data, { owner_id: form.ownerId, parent_id: form.parentId });
        this._act("branch/save", data);
      })
    );
  }

  _topics() {
    const options = [];
    for (const owner of this._data.owners.filter((o) => o.addable)) {
      const byId = new Map(owner.branches.map((b) => [b.id, b]));
      const path = (b) => (b.parent_id ? `${path(byId.get(b.parent_id))} / ${b.name}` : b.name);
      for (const branch of owner.branches)
        options.push({ id: branch.id, label: `${this._ownerName(owner)} / ${path(branch)}` });
    }
    return options.sort((a, b) => a.label.localeCompare(b.label));
  }

  _audienceField() {
    const form = this._form;
    const owner = this._data.owners.find((o) => o.branches.some((b) => b.id === form.branchId));
    if (!owner?.audiences.length) return null;
    const usual = owner.kind === "person" ? "audienceDefaultPerson" : "audienceDefaultShared";
    const labels = { household: "audienceHousehold", everyone: "audienceEveryone" };
    // A level that the tree of the chosen topic does not offer falls back to the usual one
    if (!owner.audiences.includes(form.audience)) form.audience = "default";
    return element(
      "label",
      {},
      element("span", { text: this._t("audience") }),
      element(
        "select",
        {
          "data-field": "audience",
          onchange: (event) => {
            form.audience = event.target.value;
          },
        },
        [["default", usual], ...owner.audiences.map((a) => [a, labels[a]])].map(([value, label]) =>
          element("option", { value, text: this._t(label), selected: value === form.audience })
        )
      )
    );
  }

  _memoryForm() {
    const form = this._form;
    return element(
      "div",
      {},
      this._field("text", this._t("text"), "textarea", { rows: 3, maxlength: 500 }),
      form.memoryId &&
        element(
          "label",
          {},
          element("span", { text: this._t("topic") }),
          element(
            "select",
            {
              "data-field": "branchId",
              onchange: (event) => {
                form.branchId = event.target.value;
                // Another tree offers other levels of sharing
                this._render();
              },
            },
            this._topics().map((t) =>
              element("option", { value: t.id, text: t.label, selected: t.id === form.branchId })
            )
          )
        ),
      this._data.identified && this._field("pinned", this._t("pinned"), "input", { type: "checkbox" }),
      this._field("expires", this._t("expires"), "input", { type: "date" }),
      this._audienceField(),
      this._formButtons(() => {
        const data = {
          audience: form.audience,
          branch_id: form.branchId,
          text: form.text,
          pinned: form.pinned,
          expires: form.expires || null,
        };
        if (form.memoryId) data.memory_id = form.memoryId;
        this._act("memory/save", data);
      })
    );
  }

  _memory(memory) {
    if (this._form?.kind === "memory" && this._form.memoryId === memory.id) return this._memoryForm();
    const today = new Date().toLocaleDateString("sv");
    const meta = [
      memory.author && this._t("by", { name: memory.author }),
      new Date(memory.updated).toLocaleDateString(this._hass.language),
    ].filter(Boolean);
    return element(
      "div",
      { class: "memory" },
      element("p", { text: memory.text }),
      element(
        "div",
        { class: "row meta" },
        memory.unverified && element("span", { class: "badge", text: this._t("unverified") }),
        memory.pinned && element("span", { text: `📌 ${this._t("pinned")}` }),
        memory.audience !== "default" &&
          element("span", {
            class: "badge",
            text: this._t(memory.audience === "everyone" ? "sharedEveryone" : "sharedHousehold"),
          }),
        memory.expires &&
          element("span", {
            class: memory.expires < today ? "badge" : "",
            text: `${memory.expires < today ? this._t("expired") : this._t("expires")}: ${memory.expires}`,
          }),
        element("span", { text: meta.join(" · ") })
      ),
      memory.editable &&
        element(
          "div",
          { class: "row" },
          memory.unverified &&
            this._data.identified &&
            element("button", {
              text: this._t("confirm"),
              onclick: () => this._act("memory/verify", { memory_id: memory.id }),
            }),
          element("button", {
            text: this._t("edit"),
            onclick: () =>
              this._open({
                kind: "memory",
                memoryId: memory.id,
                branchId: memory.branch_id,
                text: memory.text,
                pinned: memory.pinned,
                expires: memory.expires || "",
                audience: memory.audience,
              }),
          }),
          this._deleteButton(`memory-${memory.id}`, () =>
            this._act("memory/delete", { memory_id: memory.id })
          )
        )
    );
  }

  _newTopicButton(owner, parentId, label) {
    return element("button", {
      text: label,
      onclick: () =>
        this._open({
          kind: "newBranch",
          ownerId: owner.id,
          parentId,
          name: "",
          description: "",
          notes: "",
        }),
    });
  }

  _detail() {
    const owner = this._data.owners.find((o) => o.id === this._selected?.ownerId);
    if (!owner) return element("section", { class: "card", text: this._t("pick") });
    const branch = owner.branches.find((b) => b.id === this._selected.branchId);
    if (!branch) return this._ownerDetail(owner);

    const byId = new Map(owner.branches.map((b) => [b.id, b]));
    let depth = 0;
    for (let b = branch; b; b = byId.get(b.parent_id)) depth += 1;
    const inside = new Set([branch.id]);
    let grew = true;
    while (grew) {
      const before = inside.size;
      for (const b of owner.branches) if (inside.has(b.parent_id)) inside.add(b.id);
      grew = inside.size > before;
    }
    const total = owner.memories.filter((m) => inside.has(m.branch_id)).length;
    const memories = owner.memories.filter((m) => m.branch_id === branch.id);
    const editingBranch = this._form?.kind === "editBranch";

    return element(
      "section",
      { class: "card" },
      editingBranch
        ? this._branchForm(this._t("edit"))
        : [
            element("h2", { text: branch.name }),
            branch.unverified && element("span", { class: "badge", text: this._t("unverified") }),
            owner.shared_only && element("p", { class: "meta", text: this._t("readOnly") }),
            element("p", { text: branch.description }),
            branch.notes && element("p", { class: "meta", text: branch.notes }),
          ],
      !editingBranch &&
        element(
          "div",
          { class: "row" },
          branch.editable &&
            branch.unverified &&
            element("button", {
              text: this._t("confirm"),
              onclick: () =>
                this._act("branch/save", {
                  branch_id: branch.id,
                  name: branch.name,
                  description: branch.description,
                  notes: branch.notes,
                }),
            }),
          branch.editable &&
            element("button", {
              text: this._t("edit"),
              onclick: () =>
                this._open({
                  kind: "editBranch",
                  branchId: branch.id,
                  name: branch.name,
                  description: branch.description,
                  notes: branch.notes,
                }),
            }),
          owner.addable &&
            depth < MAX_DEPTH &&
            this._newTopicButton(owner, branch.id, this._t("newSubtopic")),
          branch.editable &&
            this._deleteButton(
              `branch-${branch.id}`,
              () => {
                this._selected = { ownerId: owner.id, branchId: branch.parent_id };
                this._act("branch/delete", { branch_id: branch.id, recursive: true });
              },
              total ? this._t("confirmRemoveAll", { count: total }) : undefined
            )
        ),
      this._form?.kind === "newBranch" && this._branchForm(this._t("newSubtopic")),
      element("h3", { text: this._t("memories") }),
      memories.length === 0 && element("p", { class: "meta", text: this._t("noMemories") }),
      memories.map((memory) => this._memory(memory)),
      owner.addable &&
        (this._form?.kind === "memory" && !this._form.memoryId
          ? this._memoryForm()
          : element(
              "div",
              { class: "row" },
              element("button", {
                class: "primary",
                text: this._t("addMemory"),
                onclick: () =>
                  this._open({
                    kind: "memory",
                    branchId: branch.id,
                    text: "",
                    pinned: false,
                    expires: "",
                    audience: "default",
                  }),
              })
            ))
    );
  }

  _ownerDetail(owner) {
    const empty = owner.branches.length === 0;
    const note = owner.shared_only && element("p", { class: "meta", text: this._t("readOnly") });
    return element(
      "section",
      { class: "card" },
      element("h2", { text: this._ownerName(owner) }),
      note,
      element("p", { text: owner.description }),
      empty && element("p", { class: "meta", text: this._t("emptySpace") }),
      element(
        "div",
        { class: "row" },
        owner.addable && this._newTopicButton(owner, null, this._t("newTopic")),
        owner.deletable &&
          this._deleteButton(`owner-${owner.id}`, () =>
            this._act("owner/delete", { owner_id: owner.id })
          )
      ),
      this._form?.kind === "newBranch" && this._branchForm(this._t("newTopic"))
    );
  }

  async _export() {
    try {
      const data = await this._call("export");
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })
      );
      const link = element("a", { href: url, download: "memory-tree.json" });
      this.shadowRoot.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      this._fail(error);
    }
  }
}

customElements.define("memory-tree-panel", MemoryTreePanel);
