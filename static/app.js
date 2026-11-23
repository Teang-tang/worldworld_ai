/* AgentCosplayer 前端主逻辑（Alpine.js） */
function agentGalApp() {
  return {
    // 状态
    messages: [],
    draft: '',
    busy: false,
    typingText: '…',
    choices: [],
    observeMode: false,
    saving: false,
    panel: '',
    toast: '',
    scene: { time: '', scene: '', focus: '' },
    stories: [],
    characters: [],
    showStoryModal: false,
    // 历史
    oldestTurn: null,
    loadingHistory: false,
    searchQ: '',
    searchResults: [],
    dateAnchors: [],
    // 世界线
    worldline: [],
    // 记忆图谱
    graphAgents: [],
    graphAgent: '',
    graphNetwork: null,

    async init() {
      await this.loadStories();
      const res = await fetch('/api/init').then(r => r.json());
      if (res.has_save) {
        this.messages = res.recent.map(m => this.decorate(m));
        this.choices = res.last_choices || [];
        this.scene = res.scene_status || this.scene;
        this.oldestTurn = this.messages.length ? Math.min(...this.messages.map(m => m.turn)) : null;
        await this.fetchCharacters();
      } else {
        this.showStoryModal = true;
      }
      if (res.has_save) await this.loadDates();
    },

    async loadStories() {
      const res = await fetch('/api/stories').then(r => r.json());
      this.stories = res.stories || [];
    },

    decorate(m) {
      return { key: `${m.role}-${m.turn}-${Math.random().toString(36).slice(2, 7)}`, ...m };
    },

    renderMarkdown(text) {
      try {
        return marked.parse(text || '');
      } catch (e) {
        return (text || '').replace(/</g, '&lt;');
      }
    },

    async startStory(storyId) {
      this.showStoryModal = false;
      this.busy = true;
      const res = await fetch('/api/new_game', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ story_id: storyId }),
      }).then(r => r.json());
      this.busy = false;
      if (res.intro) this.toastMsg('已开始新的江湖旅程');
      this.messages = [];
      if (res.opening) this.messages.push(this.decorate({ role: 'narrator', author: '旁白', content: res.opening, turn: 1 }));
      this.choices = res.choices || [];
      this.scene = res.scene_status || this.scene;
      this.oldestTurn = 1;
      await this.fetchCharacters();
    },

    async submit() {
      const text = this.draft.trim();
      if (!text || this.busy) return;
      this.draft = '';
      await this.send(text);
    },

    async send(text) {
      this.busy = true;
      this.choices = [];
      this.messages.push(this.decorate({ role: 'player', author: '你', content: text, turn: this.oldestTurn || 1 }));

      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, mode: this.observeMode ? 'observe' : 'participate' }),
      });
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n\n')) !== -1) {
          const chunk = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const line = chunk.trim();
          if (line.startsWith('data: ')) {
            this.handleEvent(JSON.parse(line.slice(6)));
          }
        }
      }
      this.busy = false;
      this.typingText = '…';
      this.scrollBottom();
      await this.fetchCharacters();
    },

    handleEvent(ev) {
      if (ev.type === 'narrator') {
        this.messages.push(this.decorate({ role: 'narrator', author: '旁白', content: ev.content, turn: ev.payload?.turn || this.oldestTurn }));
        this.typingText = '旁白落笔…';
      } else if (ev.type === 'agent') {
        this.messages.push(this.decorate({ role: 'agent', author: ev.author, content: ev.content, turn: this.oldestTurn }));
        this.typingText = ev.author + ' 正在回应…';
      } else if (ev.type === 'system') {
        this.toastMsg('新角色登场：' + ev.name);
      } else if (ev.type === 'choices') {
        this.choices = ev.choices || [];
      } else if (ev.type === 'done') {
        if (ev.consolidating) this.pollConsolidation();
      }
      this.scrollBottom();
    },

    async pollConsolidation() {
      let guard = 0;
      while (guard++ < 60) {
        await new Promise(r => setTimeout(r, 1500));
        const res = await fetch('/api/status').then(r => r.json());
        if (res.scene_status) this.scene = res.scene_status;
        if (res.new_episodes) {
          for (const ep of res.new_episodes) this.toastMsg(`${ep.display_name} 新增记忆：${ep.title}`);
        }
        if (!res.consolidating) break;
      }
    },

    scrollBottom() {
      const el = document.getElementById('messages');
      if (el) el.scrollTop = el.scrollHeight;
    },

    async onScroll() {
      const el = document.getElementById('messages');
      if (!el || el.scrollTop > 60 || this.loadingHistory || !this.oldestTurn) return;
      this.loadingHistory = true;
      const res = await fetch(`/api/history?before_turn=${this.oldestTurn}&limit=30`).then(r => r.json());
      const older = (res.messages || []).map(m => this.decorate(m));
      if (older.length) {
        this.messages = [...older, ...this.messages];
        this.oldestTurn = Math.min(...older.map(m => m.turn));
      }
      this.loadingHistory = false;
    },

    async fetchCharacters() {
      const res = await fetch('/api/characters').then(r => r.json());
      this.characters = res.characters || [];
    },

    async loadDates() {
      const res = await fetch('/api/history/dates').then(r => r.json());
      this.dateAnchors = res.anchors || [];
    },

    async jumpTo(turn) {
      this.panel = '';
      const res = await fetch(`/api/history?before_turn=${turn + 1}&limit=50`).then(r => r.json());
      this.messages = (res.messages || []).map(m => this.decorate(m));
      if (this.messages.length) this.oldestTurn = Math.min(...this.messages.map(m => m.turn));
      this.scrollBottom();
    },

    async save() {
      this.saving = true;
      const res = await fetch('/api/save', { method: 'POST' }).then(r => r.json());
      this.saving = false;
      if (res.ok) this.toastMsg('存档成功');
      else this.toastMsg('存档失败：' + (res.detail || '未知错误'));
    },

    async toggleWorldline() {
      this.panel = this.panel === 'worldline' ? '' : 'worldline';
      if (this.panel === 'worldline') {
        const res = await fetch('/api/saves').then(r => r.json());
        this.worldline = res.worlds || [];
      }
    },

    async loadSave(filename) {
      if (!confirm('读档将覆盖当前进度，确定？')) return;
      this.panel = '';
      const res = await fetch('/api/load', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename }),
      }).then(r => r.json());
      if (res.ok) {
        this.messages = res.recent.map(m => this.decorate(m));
        this.choices = res.last_choices || [];
        this.scene = res.scene_status || this.scene;
        this.oldestTurn = this.messages.length ? Math.min(...this.messages.map(m => m.turn)) : null;
        await this.fetchCharacters();
        this.toastMsg('读档成功');
      } else {
        this.toastMsg('读档失败');
      }
    },

    async deleteSave(filename) {
      if (!confirm('确定删除该存档？')) return;
      await fetch(`/api/save/${filename}`, { method: 'DELETE' });
      this.toastMsg('已删除');
      await this.toggleWorldline();
    },

    toggleSearch() { this.panel = this.panel === 'search' ? '' : 'search'; },
    toggleHistory() { this.panel = this.panel === 'history' ? '' : 'history'; if (this.panel === 'history') this.loadDates(); },
    toggleCharacters() { this.panel = this.panel === 'characters' ? '' : 'characters'; if (this.panel === 'characters') this.fetchCharacters(); },
    closeAll() { this.panel = ''; },

    async doSearch() {
      if (!this.searchQ.trim()) return;
      const res = await fetch(`/api/history/search?q=${encodeURIComponent(this.searchQ)}&limit=50`).then(r => r.json());
      this.searchResults = (res.messages || []).map(m => this.decorate(m));
    },

    flattenNodes(world) {
      const out = [];
      const walk = (nodes, depth) => {
        for (const n of nodes || []) {
          out.push({ ...n, depth });
          walk(n.children, depth + 1);
        }
      };
      walk(world.roots, 0);
      return out;
    },

    async toggleMemoryGraph() {
      this.panel = this.panel === 'graph' ? '' : 'graph';
      if (this.panel === 'graph') await this.loadGraph();
    },

    async loadGraph() {
      const res = await fetch('/api/memory-graph' + (this.graphAgent ? `?agent=${this.graphAgent}` : '')).then(r => r.json());
      this.graphAgents = res.agents || [];
      if (!this.graphAgent && this.graphAgents.length) this.graphAgent = this.graphAgents[0].name;
      this.renderGraph(res);
    },

    renderGraph(data) {
      const container = document.getElementById('graph-container');
      if (!container) return;
      const nodes = new vis.DataSet((data.nodes || []).map(n => ({
        id: n.id,
        label: n.label,
        group: n.group,
        value: n.value,
        title: n.meta?.content_preview || n.label,
      })));
      const edges = new vis.DataSet((data.edges || []).map(e => ({ from: e.from, to: e.to })));
      const options = {
        nodes: { shape: 'dot', font: { color: '#c9a66b', size: 14 } },
        edges: { color: { color: '#3d5a80' } },
        physics: { stabilization: true },
        groups: {
          episode: { color: { background: '#98c1d9' } },
          understanding: { color: { background: '#ee6c4d' } },
          missing_episode: { color: { background: '#6c757d' } },
        },
      };
      if (this.graphNetwork) this.graphNetwork.destroy();
      this.graphNetwork = new vis.Network(container, { nodes, edges }, options);
    },

    toastMsg(msg) {
      this.toast = msg;
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => { this.toast = ''; }, 2600);
    },
  };
}
